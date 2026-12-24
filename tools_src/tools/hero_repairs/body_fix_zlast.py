"""Last repairs of single heroes (loaded after the other body_fix files). What the original game models had to say was worked out by body_make_zlast.py and lies in SRC."""
import numpy as np
from PIL import Image
import body_tools as T
from body_fix_rest import all_meshes, chain, smooth, table, under
SRC, Z = T.DATA + '/zlast/', 'zm_outbreak_hero_'


def data(h):
    return np.load(SRC + '%d.npz' % h['idx'])


def grow(m, d):
    """triangles the BO3 body had lost, with their own corners, in the picture of the mesh they belong to"""
    n, wb, wv = len(m['vp']), *T.weights(m); k = wb.shape[1]; w = np.asarray(d['wb'], int).reshape(len(d['vp']), -1); one = np.zeros((len(w), max(k, w.shape[1]))); one[:, 0] = 1
    pad = lambda a: np.pad(a, ((0, 0), (0, one.shape[1] - a.shape[1])))
    m.update(vp=np.vstack([m['vp'], d['vp']]), vn=np.vstack([m['vn'], d['vn']]), u0=np.vstack([m['u0'], d['uv']]).astype('f4'), f=np.vstack([np.asarray(m['f']).reshape(-1, 3), d['f'] + n]))
    T.set_weights(m, np.vstack([pad(wb), pad(w)]), np.vstack([pad(wv), one]))


def place(m, d, count):
    """corners go to a new place; the body must be the one the data was made for"""
    assert len(m['vp']) == count, 'another body than expected'
    m['vp'], m['vn'] = np.array(m['vp'], float), np.array(m['vn'], float); m['vp'][d['on']], m['vn'][d['on']] = d['vp'], d['vn']


def bind(m, on, bones, W):
    """new weights: a full table for some corners"""
    wb, wv = T.weights(m); k = max(wb.shape[1], len(bones)); wb, wv = np.pad(wb, ((0, 0), (0, k - wb.shape[1]))), np.pad(wv, ((0, 0), (0, k - wv.shape[1])))
    wb[on], wv[on] = 0, 0; wb[on, :len(bones)], wv[on, :len(bones)] = bones, W; T.set_weights(m, wb, wv)


# ---------------------------------------------------------------- Battlefront 2004
def face(parts, h, book):
    """298, 299: the face hung 13 cm too low, under the scarf, and left a slot under the cap"""
    d, m = data(h), parts[0][1][0]; assert len(m['vp']) == 93; m['vp'], m['vn'] = d['vp'].copy(), d['vn'].copy(); T.set_weights(m, d['wb'], np.ones((93, 1)))
    return parts


def helmet(parts, h, book):
    """300: the helmet was bound to the right upper arm"""
    d, m = data(h), parts[0][1][1]; place(m, d, 1013); bind(m, d['on'], [int(d['bone'])], np.ones((len(d['on']), 1)))
    return parts


def floor(parts, h, book):
    """308: a scrap the game keeps at its zero point lay under the floor between the feet"""
    m = parts[0][1][0]; g = T.pieces(m); f = np.asarray(m['f']); top = np.full(g.max() + 1, -1e9); np.maximum.at(top, g, m['vp'][f][:, :, 2].max(1)); T.keep(m, f[top[g] > 0])
    return parts


# ---------------------------------------------------------------- Republic Commando, Empire at War
def limbs(count):
    def f(parts, h, book):
        """312: the hands of the front legs; 523: the legs"""
        d, m = data(h), parts[0][1][0]; place(m, d, count); bind(m, d['on'], d['bones'], d['W'])
        return parts
    return f


def arm(parts, h, book):
    """501, 526: right fore arm and hand"""
    grow(parts[0][1][0], data(h))
    return parts


def drape(m, bones, on, chest, belt, legs, wide=14):
    """loose cloth: shoulders with the chest, from there softly over to the seat and a part of it (legs) to both thighs and shins"""
    y, z = m['vp'][:, 1], m['vp'][:, 2]; c = smooth(z, belt, chest); hip, knee, s = smooth(-z, -belt, 45 - belt) * legs, smooth(-z, -66, -34) * .8, smooth(y, -wide, wide); hip = hip * (1 - c)
    table(m, bones, (on, [('j_spine4', c), ('j_mainroot', 1 - c - hip), ('j_hip_le', hip * (1 - knee) * s), ('j_hip_ri', hip * (1 - knee) * (1 - s)), ('j_knee_le', hip * knee * s), ('j_knee_ri', hip * knee * (1 - s))]))


def royal(parts, h, book):
    """509: the robe was tied to arms, head and knees; shirt and shins stuck out of it"""
    d, m, bones = data(h), parts[0][1][0], parts[0][0]; parts0 = {'vp': np.array(m['vp'], float), 'f': np.asarray(m['f'])}; place(m, d, 1012); on = np.zeros(1012, bool); on[d['on']] = True; drape(m, bones, on, 135, 100, .9); f = np.asarray(m['f'])
    robe = np.zeros(1012, bool); robe[f[T.pieces(parts0) == 0]] = True; assert robe[on].all(); p = m['vp']; y = np.abs(p[:, 1])   # the front of its shoulders had gone back with the arms
    k = robe & (p[:, 0] > 0) & (y < 28) & (p[:, 2] > 125) & (p[:, 2] < 152); a = 1 - smooth(y, 19, 28); p[k, 0] += (a * np.maximum(12.8 - (y / 18) ** 2 * 3.8 - p[:, 0], 0))[k]
    names = [b[0] for b in bones]; k &= ~on; arm = smooth(y, 12, 30); s = p[:, 1] > 0
    collar = np.zeros(1012, bool); collar[f[T.pieces(parts0) == 1]] = True; q = collar & (p[:, 0] > -5) & (y < 24) & (p[:, 2] < 153); p[q, 0] = np.maximum(p[q, 0], (14.2 - (y / 18) ** 2 * 3.8)[q])      # its hood lies on top
    table(m, bones, (k, [('j_spine4', 1 - arm), ('j_shoulder_le', arm * s), ('j_shoulder_ri', arm * ~s)])); on = robe
    robe = {**m, 'f': f[on[f].all(1)]}
    under(parts, [(m, ~on & ~collar)], [robe], ('j_spine4', 'j_spineupper', 'j_spinelower', 'j_mainroot', 'j_hip_le', 'j_hip_ri', 'j_knee_le', 'j_knee_ri', 'j_clavicle_le', 'j_clavicle_ri'), 20, 150, 1.5)
    hips = np.isin(T.main_bone(m), [names.index(x) for x in ('j_mainroot', 'j_hip_le', 'j_hip_ri', 'j_knee_le', 'j_knee_ri')]) & (m['vp'][:, 2] < 112); sides(m, f, parts0)
    z = m['vp'][:, 2]; low = ~collar & (z < 100) & (on | hips)
    stride(m, bones, low)                                                         # robe and trousers go the same way in a step, so the shins stay inside
    T.keep(m, f[~(hips & ~on & ~collar & (z > 22))[f].all(1)])                     # thighs nobody can see in the closed robe would come through its few big faces at the knee
    p, g, f = m['vp'], T.pieces(m), np.asarray(m['f'])
    for k in range(g.max() + 1):                                                  # what is left of the shins ends a hand above the hem
        q = np.unique(f[g == k]); x = p[q]
        if x[:, 2].min() < 5:
            top, foot = x[:, 2] > 30, x[x[:, 2] < 5].mean(0); x[top] -= (x[top] - foot) * ((x[top, 2] - 21) / (x[top, 2] - foot[2]))[:, None] * [.6, .6, 1]; p[q] = x
            on = np.zeros(len(p), bool); on[q] = x[:, 2] > 15; stride(m, bones, on)
    return parts


def sides(m, f, was):
    """the robe is open at both sides; the edge of the back part goes under the edge of the front part, so nobody looks through him from the side"""
    p, g = m['vp'], T.pieces(was); _u, w = np.unique(np.round(was['vp'] / .02).astype(int), axis=0, return_inverse=True); w = w.reshape(-1); at = lambda k: np.where(w == w[k])[0]
    for front, back in (((762, 764, 766, 768), (853, 848, 842, 835)), ((790, 784, 785, 786), (906, 907, 908, 909))):
        for a, b in zip(front, back):
            assert abs(p[a, 2] - p[b, 2]) < 1.5, 'another robe than expected'
            p[at(b), 0], p[at(b), 1] = p[a, 0] + .7, np.sign(p[a, 1]) * 18.5


def stride(m, bones, on, wide=9):
    """from the belt down everything goes over from the seat to thighs and shins, at the hem wholly with the shins"""
    y, z = m['vp'][:, 1], m['vp'][:, 2]; hip, knee, s = smooth(-z, -100, -58), smooth(-z, -66, -24), smooth(y, -wide, wide)
    table(m, bones, (on, [('j_mainroot', 1 - hip), ('j_hip_le', hip * (1 - knee) * s), ('j_hip_ri', hip * (1 - knee) * (1 - s)), ('j_knee_le', hip * knee * s), ('j_knee_ri', hip * knee * (1 - s))]))


def cape(parts, h, book):
    """495: the cape was tied to neck, elbows and shoulders and covered the helmet"""
    d, m, bones = data(h), parts[0][1][0], parts[0][0]; place(m, d, 879); on = np.zeros(879, bool); on[d['on']] = True; drape(m, bones, on, 125, 95, .4, 30)
    f, y, z, names = np.asarray(m['f']), m['vp'][:, 1], m['vp'][:, 2], [b[0] for b in bones]; g, cloth = T.pieces(m), np.zeros(879, bool); cloth[f[g == g[on[f].all(1)][0]]] = True      # some of its corners at the ribs swung with the arms and tore it open
    table(m, bones, (cloth & (z < 120) & np.isin(T.main_bone(m), [names.index('j_shoulder_le'), names.index('j_shoulder_ri')]), [('j_spine4', .65 * smooth(z, 95, 125)), ('j_mainroot', .65 - .65 * smooth(z, 95, 125)), ('j_shoulder_le', .35 * (y > 0)), ('j_shoulder_ri', .35 * (y <= 0))]))
    p = m['vp']; k = ~cloth & (T.main_bone(m) == names.index('j_spineupper')) & (p[:, 0] < -9) & (np.abs(y) > 15) & (z > 130) & (z < 140); assert 2 <= k.sum() <= 8, k.sum()
    p[k, 0] += 5; p[k, 1] *= .9                                                   # the shoulder blades came through the cape when an arm was raised
    return parts


# ---------------------------------------------------------------- the others
def trunks(parts, h, book):
    """108: the black upper ends of the thighs stood out of the red trunks at both hips"""
    m = parts[0][1][0]; assert len(m['vp']) == 362; p = m['vp'] = np.array(m['vp'], float); k = (p[:, 2] > 105) & (p[:, 2] < 107) & (np.abs(np.abs(p[:, 1]) - 21.7) < .8) & (np.abs(p[:, 0] + 3) < 7)
    k &= T.main_bone(m) == [b[0] for b in parts[0][0]].index('j_spinelower'); assert k.sum() == 8
    p[k] = np.column_stack([-1.5 + (p[k, 0] + 3) * .5, np.sign(p[k, 1]) * 15.5, np.full(k.sum(), 99.)])
    return parts


def part(parts, material, corners):
    """the one mesh of a LEGO figure with this picture and this number of corners"""
    m = [m for m in all_meshes(parts) if m['m'] == material and len(m['vp']) == corners]; assert len(m) == 1, (material, corners, len(m))
    return m[0]


def black(parts, h, book):
    """711: the pale head of the LEGO man showed as a white ring between helmet and body; it gets the black of the helmet, from the same picture"""
    u = np.asarray(part(parts, 'lego_711_t0', 1652)['u0'], float); m = part(parts, 'lego_711_t0', 259); m['u0'] = np.tile(np.median(u, 0), (259, 1)).astype('f4')
    return parts


def tail(parts, h, book):
    """447: the end of the head tail sank into the cape at the back; it hangs over the cape now"""
    m = part(parts, 'lego_447_t0', 960); p = m['vp'] = np.array(m['vp'], float); p[:, 0] -= 15 * smooth(-p[:, 2], -161, -138) * smooth(-p[:, 0], 6, 15)
    return parts


def shoulders(parts, h, book):
    """26: the upper rims of the arm tubes stood as points above the shoulders"""
    m = parts[0][1][0]; assert len(m['vp']) == 2840; p = m['vp'] = np.array(m['vp'], float); g = T.pieces(m); arm = np.zeros(2840, bool); names = [b[0] for b in parts[0][0]]
    for k in range(g.max() + 1):
        q = np.unique(np.asarray(m['f'])[g == k]); arm[q] = len(q) == 106 and p[q, 2].max() > 150
    assert arm.sum() == 212; z = p[:, 2]; k = arm & (z > 148.2); p[k, 2] = 148.2 + (z[k] - 148.2) * .3
    table(m, parts[0][0], (arm & (T.main_bone(m) == names.index('j_neck')), [('j_spine4', 1.)]))
    main = T.main_bone(m); on = np.isin(main, [names.index(x) for x in ('j_mainroot', 'j_spinelower', 'j_spineupper', 'j_spine4')]) & ~arm & (z > 96) & (z < 146)      # every ring of the dress hung on one bone: it broke like a tin tube when the chest turned
    a, b, c = smooth(z, 97, 111), smooth(z, 106, 126), smooth(z, 118, 142); table(m, parts[0][0], (on, [('j_mainroot', 1 - a), ('j_spinelower', a * (1 - b)), ('j_spineupper', a * b * (1 - c)), ('j_spine4', a * b * c)]))
    return parts


def visor(parts, h, book):
    """390: the visor is a glass part of its own, black with a blue shine; it had been left out"""
    d = data(h); n = Z + 'bf17t_l_special_repcom_visor'; b, ms, own = parts[0]; k = np.full((len(d['vp']), 1), int(d['wb'])); ms.append(T.mesh(n, d['vp'], d['vn'], d['uv'] * 2 - [1, 0], d['f'], k, np.ones(k.shape)))
    base, mine = own or T.painted(book, {}), T.painted(book, {n: SRC + '390_visor.png'})
    parts[0] = (b, ms, lambda name, o, tex: (mine if name == n else base)(name, o, tex))
    return parts


def pack(parts, h, book):
    """390: the upper half of the back pack turned with the head, and so did the inner edges of the shoulder plates; the pack rides the chest, the plates their shoulders"""
    m, bones = parts[0][1][0], parts[0][0]; assert m['m'].endswith('repcom_body_01'); v, f, g, (wb, wv), names = m['vp'], np.asarray(m['f']), T.pieces(m), T.weights(m), [b[0] for b in bones]; on, wb = np.zeros(len(v), bool), wb.copy(); up = np.isin(wb, [names.index('j_head'), names.index('j_neck')])
    for k in range(g.max() + 1):
        q = np.unique(f[g == k]); a, b = v[q].min(0), v[q].max(0)
        if a[0] < -34 and b[0] < -10 and a[2] > 110:
            on[q] = True
        elif len(q) > 900 and np.abs(v[q, 1].mean()) > 20 and a[2] > 130:
            i = np.zeros(len(v), bool); i[q] = True; wb[up & i[:, None]] = names.index('j_clavicle_le' if v[q, 1].mean() > 0 else 'j_clavicle_ri')
    assert 2400 < on.sum() < 2900, on.sum(); T.set_weights(m, wb, wv); table(m, bones, (on, [('j_spine4', 1.)]))
    return parts


def guard(parts, h, book):
    """272: this game has the model without its pictures; the first Force Unleashed has the same model with them"""
    g = T.painted(book, {Z + 'tfu2_royal_guard_m%d' % k: SRC + '272_%s.png' % p for k, p in enumerate(('helmet', 'props', 'body', 'body'))})
    hood, suit = [next(m for m in all_meshes(parts) if m['m'].endswith('guard_m%d' % k)) for k in (0, 2)]; z = suit['vp'][:, 2]      # the collar of the undersuit came through the hood over the right shoulder
    under(parts, [(suit, z > 144)], [hood], ('j_spine4', 'j_clavicle_le', 'j_clavicle_ri', 'j_neck', 'j_spineupper'), 144, 165, 1.)
    return [(b, m, g) for b, m, _f in parts]


def flap(parts, h, book):
    """273: the upper edge of the back flap had the picture places of another part, so half the picture was drawn as stripes under the belt; and a notch in the edge showed the white trousers"""
    m = parts[0][1][0]; assert m['m'].endswith('leiab'); v, u, f = np.array(m['vp'], float), np.array(m['u0'], float), np.asarray(m['f']); on = np.zeros(len(v), bool); on[f[T.pieces(m) == 0]] = True
    on &= u[:, 1] < -.9; assert 50 < on.sum() < 300, on.sum(); u[on] = np.column_stack([.389 + (13.7 - v[on, 1]) * .00615, np.full(on.sum(), -.531)]); v[on & (v[:, 2] < 104), 2] = 107.5; m['vp'], m['u0'] = v, u.astype('f4')
    return parts


def hips(parts, h, book):
    """281: the trousers came through the skirt at both hips; the skirt bends in there"""
    m = next(m for m in all_meshes(parts) if m['m'].endswith('kitfisto_body')); names = [b[0] for b in parts[0][0]]; p = m['vp'] = np.array(m['vp'], float); z = p[:, 2]
    k = np.isin(T.main_bone(m), [names.index(x) for x in ('j_mainroot', 'j_hip_le', 'j_hip_ri')]) & (z > 78) & (z < 98); a = (1 - .3 * smooth(z, 78, 90))[k]; p[k, 0] = -2 + (p[k, 0] + 2) * a; p[k, 1] *= a
    return parts


def legs_on_floor(parts, top, end, low, to):
    """everything of the legs that lies below `end` goes up in one piece, between `end` and `top` they get shorter: the lowest point `low` comes to `to`"""
    names = [b[0] for b in parts[0][0]]; no = [i for i, n in enumerate(names) if any(x in n for x in ('shoulder', 'elbow', 'wrist', 'thumb', 'index', 'mid', 'ring', 'pinky'))]
    for m in all_meshes(parts):
        p = m['vp'] = np.array(m['vp'], float); k = ~np.isin(T.main_bone(m), no); p[k, 2] += (to - low) * np.clip((top - p[k, 2]) / (top - end), 0, 1)


def kul(parts, h, book):
    """290: his feet stood 13 cm in the floor; shorter thighs, the feet as they are"""
    legs_on_floor(parts, 92, 22, min(m['vp'][:, 2].min() for m in all_meshes(parts)), 0)
    m = next(m for m in all_meshes(parts) if m['m'].endswith('kteska_body')); p, f, g = m['vp'], np.asarray(m['f']), T.pieces(m)      # the axle inside the knee block turns with the block, the cap in front of it halfway
    for k in range(g.max() + 1):
        q = np.unique(f[g == k]); on = np.zeros(len(p), bool); on[q] = True; a, b = p[q].min(0), p[q].max(0); s = '_le' if a[1] > 0 else '_ri'
        if len(q) == 34 and 55 < a[2] < 58:
            table(m, parts[0][0], (on, [('j_hip' + s, 1.)]))
        elif len(q) == 72 and 52 < a[2] < 55 and a[0] > 0:
            table(m, parts[0][0], (on, [('j_hip' + s, .5), ('j_knee' + s, .5)]))
    return parts


def yoda(parts, h, book):
    """280: his feet sloped down to the heel, 26 cm into the floor, and the hem hung 12 cm in it; feet turned flat, robe and legs shorter"""
    m = parts[0][1][0]; assert len(m['vp']) == 7488; f, g = np.asarray(m['f']), T.pieces(m); p = np.array(m['vp'], float); low = p[np.unique(f[g == 1]), 2].min(); foot = [np.unique(f[g == k]) for k in range(g.max() + 1)]
    foot = np.concatenate([q for q in foot if p[q, 2].max() < 15]); x = p[foot]; a = np.radians(17); legs_on_floor(parts, 95, 0, low, 2.5)
    x[:, 0], x[:, 2] = x[:, 0] * np.cos(a) + x[:, 2] * np.sin(a), x[:, 2] * np.cos(a) - x[:, 0] * np.sin(a); x[:, 2] -= x[:, 2].min(); x[:, 0] += p[foot, 0].max() - x[:, 0].max(); m['vp'][foot] = x
    return parts


def crotch(parts, h, book):
    """250: the triangles between the thighs lie on the empty dark margin of his picture and looked like a hole under the rump; they get the fur of his own legs"""
    m = parts[0][1][0]; f, u, c = np.asarray(m['f']).reshape(-1, 3).copy(), np.asarray(m['u0'], float), m['vp'][np.asarray(m['f'])].mean(1); assert len(u) == 685
    im = np.asarray(Image.open(book.picture(book.j['material'][m['m'].lower()]['colorMap'])).convert('RGB'), float); H, W = im.shape[:2]; q = np.einsum('sk,tkj->tsj', T._S, u[f])
    light = im[(np.mod(q[..., 1], 1) * H).astype(int) % H, (np.mod(q[..., 0], 1) * W).astype(int) % W].mean((1, 2)); k = (np.abs(c[:, 1]) < 6) & (c[:, 2] > 70) & (c[:, 2] < 90) & (light < 100)
    old, new = np.unique(f[k], return_inverse=True); n = len(u); wb, wv = T.weights(m); p = m['vp'][old]; assert 8 <= k.sum() <= 14, k.sum()
    m.update(vp=np.vstack([m['vp'], p]), vn=np.vstack([m['vn'], np.asarray(m['vn'])[old]]), u0=np.vstack([u, np.column_stack([.33 + p[:, 1] * .005, 1.77 + (p[:, 0] - p[:, 2] + 80) * .005])]).astype('f4')); f[k] = n + new.reshape(-1, 3); m['f'] = f
    for x in set(m) - {'vp', 'vn', 'u0', 'wb', 'wv', 'f', 'm', 'mi'}:                  # other layers have no new corners
        del m[x]
    T.set_weights(m, np.vstack([wb, wb[old]]), np.vstack([wv, wv[old]])); return parts


def outward(parts, h, book):
    """Republic Commando and Republic Heroes: the normals point into the body, so every triangle shows its back to the outside. Turned only where that is so"""
    ms = all_meshes(parts); c = np.concatenate([m['vp'] for m in ms]).mean(0); vol = 0.
    for m in ms:
        v, f = np.asarray(m['vp'], float) - c, np.asarray(m['f']).reshape(-1, 3); q = v[f]; n = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]); vol += ((q.mean(1) * n).sum(1) * np.sign((n * np.asarray(m['vn'], float)[f].sum(1)).sum(1))).sum() / 6
    if vol < 0:
        for m in ms:
            m['vn'] = -np.asarray(m['vn'], float)
    return parts


INSIDE_OUT = [*range(87, 93), *range(276, 293), *range(309, 314)]
FIX = {298: face, 299: face, 300: helmet, 308: floor, 312: limbs(2106), 523: limbs(781), 501: arm, 526: arm, 509: royal, 495: cape, 108: trunks, 390: chain(pack, visor), 272: guard, 711: black, 26: shoulders, 447: tail, 250: crotch, 273: flap, 280: yoda, 281: hips, 290: kul}
for _i in INSIDE_OUT:
    FIX[_i] = chain(*[f for f in (FIX.get(_i), outward) if f])
