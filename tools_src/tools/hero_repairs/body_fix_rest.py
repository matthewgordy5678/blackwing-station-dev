"""Repairs of single heroes from games nobody else looks after (Bounty Hunter, Force Unleashed, Battlefront 2005, Empire at War, Jedi Academy).
The parts and pictures come from the heroes' own game models: body_make_rest.py put them in SRC. Bone lists differ (117 or 78 bones): always look names up."""
import glob
import os
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree
import body_tools as T
SRC, Z = T.DATA + '/rest/', 'zm_outbreak_hero_'


def layer(name):
    """the see-through layer of an original picture"""
    return np.asarray(Image.open(SRC + name + '.png').convert('RGBA'))[..., 3]


def rgb(name):
    return Image.open(SRC + name + '.png').convert('RGB')


def extra(name):
    """a piece the BO3 body had left out, already in the right place"""
    d = np.load(SRC + name + '.npz')
    return T.mesh(str(d['m']), d['vp'], d['vn'], d['uv'], d['f'], d['wb'], d['wv'])


def all_meshes(parts):
    return [m for _b, meshes, _f in parts for m in meshes]


def tidy(parts):
    """no empty meshes"""
    for _b, meshes, _f in parts:
        meshes[:] = [m for m in meshes if len(m['f'])]
    return parts


def under(parts, body, cloth, bones, low, high, gap=1.2):
    """what comes through a skirt or poncho goes back under it: the corners of body [(mesh, which corners)] near the cloth and outside it move in, to gap cm behind it"""
    names = [b[0] for b in parts[0][0]]; use = [names.index(b) for b in bones]; P, N = [], []
    for c in cloth:
        f = np.asarray(c['f']).reshape(-1, 3); v, n = c['vp'][f], np.cross(c['vp'][f[:, 1]] - c['vp'][f[:, 0]], c['vp'][f[:, 2]] - c['vp'][f[:, 0]])
        n = n / (np.linalg.norm(n, axis=1)[:, None] + 1e-9); n = n * np.sign((n * c['vn'][f].mean(1)).sum(1))[:, None]
        for w in ((1, 1, 1), (4, 1, 1), (1, 4, 1), (1, 1, 4), (1, 1, 0), (0, 1, 1), (1, 0, 1), (1, 0, 0), (0, 1, 0), (0, 0, 1)):
            P.append((v * (np.array(w) / sum(w))[None, :, None]).sum(1)); N.append(n)
    P, N = np.concatenate(P), np.concatenate(N); mid = parts[0][0][names.index('j_mainroot')][2]
    k = ((P[:, :2] - np.asarray(mid)[:2]) * N[:, :2]).sum(1) > 0; P, N = P[k], N[k]; t = cKDTree(P)     # only the outer side of the cloth
    for m, mine in body:
        p = m['vp']; on = np.where(mine & np.isin(T.main_bone(m), use) & (p[:, 2] > low) & (p[:, 2] < high))[0]
        for _ in range(3):
            d, i = t.query(p[on], 6); w = 1 / (d + .5); w = (w / w.sum(1)[:, None])[..., None]; n = (N[i] * w).sum(1); n /= np.linalg.norm(n, axis=1)[:, None] + 1e-9
            out = ((p[on] - (P[i] * w).sum(1)) * n).sum(1) + gap; p[on] -= n * (np.clip(out, 0, 12) * (d[:, 0] < 14))[:, None]


def table(m, bones, rows):
    """new weights for some corners: rows = (which corners, [(bone name, how much per corner)])"""
    names = [b[0] for b in bones]; on, what = rows; wb, wv = T.weights(m); k = max(wb.shape[1], len(what)); n = len(wb)
    wb, wv = np.pad(wb, ((0, 0), (0, k - wb.shape[1]))), np.pad(wv, ((0, 0), (0, k - wv.shape[1]))); wv[on] = 0
    for j, (b, v) in enumerate(what):
        wb[on, j] = names.index(b); wv[on, j] = np.broadcast_to(v, n)[on]
    T.set_weights(m, wb, wv)


def smooth(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)


def gown(m, bones, on, top, wide=14):
    """a long robe that was fixed to single leg bones tears into sheets: from the belt down it goes over softly from the seat to both thighs and shins"""
    y, z = m['vp'][:, 1], m['vp'][:, 2]; hip, knee, s = smooth(-z, -top, 45 - top) * .92, smooth(-z, -66, -34) * .85, smooth(y, -wide, wide)
    table(m, bones, (on, [('j_mainroot', 1 - hip), ('j_hip_le', hip * (1 - knee) * s), ('j_hip_ri', hip * (1 - knee) * (1 - s)), ('j_knee_le', hip * knee * s), ('j_knee_ri', hip * knee * (1 - s))]))


def follow(cloth, body, far=7.0):
    """a skirt moves like the legs under it (their weights, evened out), so they do not come through in a stride"""
    p, W = [], []; n = 1 + max(int(np.max(b['wb'])) for b in body)
    for b in body:
        wb, wv = T.weights(b); w = np.zeros((len(wb), n)); np.add.at(w, (np.arange(len(wb))[:, None], wb), wv); p.append(b['vp']); W.append(w)
    p, W = np.concatenate(p), np.concatenate(W); d2 = ((cloth['vp'][:, None] - p[None]) ** 2).sum(2); a = np.exp(-(d2 - d2.min(1)[:, None]) / (2 * far ** 2)); w = a @ W / a.sum(1)[:, None]
    o = np.argsort(-w, axis=1)[:, :4]; T.set_weights(cloth, o, np.take_along_axis(w, o, 1))


def hidden(parts, low, high, bones=('j_mainroot', 'j_hip_le', 'j_hip_ri', 'j_knee_le', 'j_knee_ri')):
    """trousers nobody can see under a closed robe are left out"""
    names = [b[0] for b in parts[0][0]]; use = [names.index(b) for b in bones]
    for m in all_meshes(parts):
        z = m['vp'][:, 2]; k = np.isin(T.main_bone(m), use) & (z > low) & (z < high); T.keep(m, m['f'][~k[m['f']].all(1)])


def feet(parts, turn):
    """feet that point into the floor or the air: turned flat about the ankle (degrees, plus = toes down), then lifted onto the floor by a shorter shin"""
    names = [b[0] for b in parts[0][0]]; a = np.radians(turn)
    for s in ('_le', '_ri'):
        A, K = [np.asarray(parts[0][0][names.index(b + s)][2]) for b in ('j_ankle', 'j_knee')]; mine = [names.index(b + s) for b in ('j_ankle', 'j_ball')]; todo = []
        for m in all_meshes(parts):
            wb, wv = T.weights(m); w = (wv * np.isin(wb, mine)).sum(1); d = m['vp'] - A
            m['vp'] = m['vp'] + w[:, None] * (np.column_stack([d[:, 0] * np.cos(a) + d[:, 2] * np.sin(a), d[:, 1], -d[:, 0] * np.sin(a) + d[:, 2] * np.cos(a)]) - d); todo.append((m, w > .5))
        low = min(m['vp'][k, 2].min() for m, k in todo if k.any())
        for m, _k in todo:
            z = m['vp'][:, 2]; side = np.sign(m['vp'][:, 1]) == (1 if s == '_le' else -1); m['vp'][:, 2] = z - low * np.clip((K[2] - z) / (K[2] - A[2]), 0, 1) * side
    return parts


def paint(parts, book, pictures, gloss=None):
    """own colour pictures {material: image}; gloss {material: 0..255} where the game's surface is much smoother than our flat stand-in"""
    base = T.painted(book, pictures)

    def f(name, own, tex):
        row = base(name, own, tex); g = {k.lower(): v for k, v in (gloss or {}).items()}.get(name.lower())
        if g is not None:
            p = '%s/%s_g.png' % (tex, own); Image.new('RGBA', Image.open(row[1]['albedo']).size, (g, g, g, 255)).save(p); row[0]['roughness']['path'] = p
        return row
    return [(b, m, f) for b, m, _f in parts]


# ---------------------------------------------------------------- Bounty Hunter: the game's own pictures, real holes, Rozatta on her feet
BH = {131: {'jango_jangomap_rgba': 'jangomap_rgba', 'jango_ref_glass': 'ref_glass'},
      132: {'zam_zam_' + k: 'zam_' + k for k in ('body', 'specs', 'collar', 'head')},
      133: {'montross_montross_body': 'montross_body', 'montross_montross_helmet': 'montross_helmet', 'montross_ref_glass': 'ref_glass'},
      134: {**{'komari_hum_komarivosa_' + k: 'hum_komarivosa_' + k for k in ('body', 'eye', 'head')},
            **{'komari_' + a: 'hum_komarivosa_' + b for a, b in (('m1', 'teeth01'), ('m2', 'teeth02'), ('m5', 'hair01'), ('m6', 'skirt01'), ('m7', 'skirt02'))}},
      135: {**{'rozatta_ctr_rozatta_' + k: 'ctr_rozatta_' + k for k in ('head', 'sash', 'lash', 'body')}, 'rozatta_m1': 'ctr_rozatta_slippers', 'rozatta_m3': 'ctr_rozzatta_feather'}}
HOLES = ('hair01', 'skirt01', 'skirt02', 'teeth01', 'teeth02', 'zam_collar', 'zam_specs', 'lash', 'sash', 'feather', 'slippers')   # on the others the layer is only shine


def bounty(parts, h, book):
    names = {Z + 'bh_' + k: v for k, v in BH[h['idx']].items()}; low = min(x['vp'][:, 2].min() for x in all_meshes(parts))
    for m in all_meshes(parts):
        n = names.get(m['m'])
        if n and n.endswith(HOLES):
            T.cut(m, layer('bh_' + n), 3)
        if h['idx'] == 135:                                                     # she flies in the game and her feet hang 38 cm under our floor: shorter lower legs
            z = m['vp'][:, 2]; m['vp'][:, 2] = np.where(z < 75, 75 + (z - 75) * 75 / (75 - low), z)
    return paint(tidy(parts), book, {k: rgb('bh_' + v) for k, v in names.items()})


# ---------------------------------------------------------------- The Force Unleashed
def juno(parts, h, book):
    """her face picture is much darker than the skin of her body picture (the game lit it with a skin shader); hair strips get their gaps"""
    a = layer('tfu_juno_hair')
    for m in all_meshes(parts):
        if m['m'].endswith(('juno_m7', 'juno_m8')):
            T.cut(m, a, 1)
    pic = lambda k: Image.open(book.picture(book.j['material'][Z + 'tfu1_juno_' + k]['colorMap'])).convert('RGB')
    face = pic('m5'); f, b = np.asarray(face, float), np.asarray(pic('m0'), float); H, W = f.shape[:2]
    neck, light = f[int(H * .8):int(H * .97), W // 4:3 * W // 4].mean((0, 1)), b[int(b.shape[0] * .3):int(b.shape[0] * .4), int(b.shape[1] * .1):int(b.shape[1] * .2)].mean((0, 1))
    new = lambda x, k: Image.fromarray((x * k).clip(0, 255).astype(np.uint8)); M = {m['m'][-2:]: m for m in all_meshes(parts)}
    def tone(m, x, z0, z1):                                                     # mean colour of the picture where this part of the body shows it
        z = m['vp'][m['f']][:, :, 2].mean(1); p = np.einsum('sk,tkj->tsj', T._S, np.asarray(m['u0'], float)[m['f'][(z > z0) & (z < z1)]]).reshape(-1, 2)
        return x[(p[:, 1] * x.shape[0]).astype(int) % x.shape[0], (p[:, 0] * x.shape[1]).astype(int) % x.shape[1]].mean(0)
    k, c = light / neck, np.asarray(pic('m2'), float); k2 = tone(M['m5'], f, 150, 160) * k / tone(M['m2'], c, 140, 160)                                          # chest and arms get the tone of the neck
    face, coat = M['m5'], M['m1']; q = np.where(coat['vp'][:, 2] > 152)[0]; t = cKDTree(face['vp'])
    for _ in range(3):                                                          # the points of the collar stood in her cheeks
        d, i = t.query(coat['vp'][q], 4); n = face['vn'][i].mean(1); n = n / (np.linalg.norm(n, axis=1)[:, None] + 1e-9)
        coat['vp'][q] += n * (np.clip(.9 - ((coat['vp'][q] - face['vp'][i].mean(1)) * n).sum(1), 0, 4) * (d[:, 0] < 4))[:, None]
    z, x = face['vp'][:, 2], face['vp'][:, 0]; T.keep(face, face['f'][~((z < 158) & (x < 1))[face['f']].all(1)])                                          # the back of the neck lies in the cloth of the jacket
    return paint(tidy(parts), book, {Z + 'tfu1_juno_m5': new(f, k), Z + 'tfu1_juno_m6': new(f, k), Z + 'tfu1_juno_m2': new(c, k2)})


def shaakti(parts, h, book):
    """head tails and front cloth were left out; chains and torn cloth have gaps"""
    parts[0][1].extend([extra('shaakti_tails'), extra('shaakti_flap')]); a, c, n = [layer('tfu_shaakti_' + x) for x in ('tendrils', 'cloth', 'necklace')]
    for m in all_meshes(parts):
        if m['m'].endswith(('shaakti_m4', 'shaakti_m12')):
            T.cut(m, a)
        elif m['m'].endswith('shaakti_m3'):
            T.cut(m, c)
        elif m['m'].endswith('shaakti_m9'):
            T.cut(m, n, 3)
    return tidy(parts)


def vader(parts, h, book):
    """robe and cape were left out; the helmet is one flat grey in the game too, but black and shiny there"""
    parts[0][1].extend([extra('vader_robe'), extra('vader_cape')]); black = Image.new('RGB', (64, 64), (13, 13, 15))
    return paint(parts, book, {Z + 'tfu1_vader_cape': rgb('tfu_vader_cape'), Z + 'tfu1_vader_m0': black, Z + 'tfu1_vader_m6': black}, {Z + 'tfu1_vader_m0': 200, Z + 'tfu1_vader_m6': 200})


def maris(parts, h, book):
    """her braids and the straps at belt and boots were left out"""
    parts[0][1].append(extra('maris_braids'))
    return parts


def kota(parts, h, book):
    """the red robe panels and the front cloth were left out"""
    parts[0][1].extend([extra('kota_robe'), extra('kota_flap')])
    return parts


def boba2(parts, h, book):
    """the cape hangs 60 cm under the floor: its lower part is made shorter, so it ends above the heels"""
    for m in all_meshes(parts):
        if m['m'].endswith('boba_fett_m0') and m['vp'][:, 2].min() < 0:
            z, top, end = m['vp'][:, 2], 120., 16.; m['vp'][:, 2] = np.where(z < top, top + (z - top) * (top - end) / (top - z.min()), z)
    return parts


def leia2(parts, h, book):
    """her trousers came through the back of the poncho"""
    for m in all_meshes(parts):
        if m['m'].endswith('leiab'):                                            # one mesh, one picture: the trousers are the picture islands that are mostly white
            f, a = np.asarray(m['f']), np.asarray(Image.open(book.picture(book.j['material'][m['m'].lower()]['colorMap'])).convert('RGB')).astype(int); H, W = a.shape[:2]
            uv = np.mod(np.asarray(m['u0'], float)[f].mean(1), 1); white = a[(uv[:, 1] * H).astype(int), (uv[:, 0] * W).astype(int)].min(1) > 150; g = T.pieces({'vp': np.column_stack([m['vp'], np.asarray(m['u0'], float) * 20]), 'f': f})
            leg = (np.bincount(g, white) / np.bincount(g) > .6)[g]; mine = np.zeros(len(m['vp']), bool); mine[f[leg]] = True
            back = m['vp'][:, 0] < -5; under(parts, [(m, mine & back)], [{**m, 'f': f[~leg]}], ('j_mainroot', 'j_hip_le', 'j_hip_ri', 'j_spinelower'), 60, 112)
            wb, wv = T.weights(m); z = m['vp'][:, 2]; hem = np.where(~mine & back & (z > 55) & (z < 101))[0]; leg = np.where(mine & (z > 50) & (z < 112))[0]      # the hem moves with the leg under it
            i = cKDTree(m['vp'][leg]).query(m['vp'][hem])[1]; wb[hem], wv[hem] = wb[leg[i]], wv[leg[i]]; T.set_weights(m, wb, wv)
    return parts


# ---------------------------------------------------------------- Battlefront 2005 and 2004
def kit(parts, h, book):
    """his head tails are a file of their own in the game, the skirt is loose cloth: both were left out, the head was open"""
    skirt = extra('kit_skirt'); under(parts, [(m, m['vp'][:, 0] < 9) for m in all_meshes(parts)], [skirt], ('j_mainroot', 'j_hip_le', 'j_hip_ri'), 74, 104, 3.0)
    v = skirt['vp']; v[:, 2] += 7 * smooth(v[:, 0], 2, 10) * smooth(v[:, 2] - v[v[:, 0] > 8][:, 2].max(), -9, 0)                                               # its front edge goes up behind the belt
    follow(skirt, all_meshes(parts), 3.5); hidden(parts, skirt['vp'][:, 2].min() + 4, 101); parts[0][1].extend([extra('kit_tails'), skirt])
    return parts


def torn(parts, h, book):
    """small torn hems (about 1% of the picture) that body_fix_cut.py passes over"""
    for m in all_meshes(parts):
        if m['m'].endswith(('tfu2_starkiller_m0', 'tfu2_starkiller_m4', 'tfu2_starkiller_m5', 'tfu2_kota_m0', 'tfu2_kota_m1')):
            T.cut(m, T.alpha(book, m['m']), 3)
    return tidy(parts)


CLOTH = (19, 20, 22, 24, 31, 50, 59, 61, 72, 73, 74, 75, 76, 77, 79, 80, 82, 247, 251, 253)


def cloth(parts, h, book):
    """capes, skirts, a sash and Ki-Adi's hair: loose cloth in the game, left out by the BO3 fit"""
    new = [extra(os.path.basename(p)[:-4]) for p in sorted(glob.glob(SRC + 'cloth_%d_*.npz' % h['idx']))]; own = [m['m'] for m in new if '_cloth_' in m['m']]
    if h['idx'] in (19, 74, 76, 77, 79, 247):
        under(parts, [(m, m['vp'][:, 0] < 9) for m in all_meshes(parts)], new[:1], ('j_mainroot', 'j_hip_le', 'j_hip_ri'), 62, 102)
    if h['idx'] == 80:                                                          # the robe ended under the jacket: its upper edge goes up and in behind the hem
        v = new[0]['vp']; a = np.degrees(np.arctan2(v[:, 1], v[:, 0] + 4)); edge = np.interp(np.abs(a), (0, 60, 90, 120, 150, 180), (84, 85, 90, 93, 97, 99)); k = smooth(v[:, 2] - edge, -9, 0) * smooth(np.abs(a), 60, 110)
        v[:, 2] += 9 * k; v[:, 0] += (0 - v[:, 0]) * .1 * k; v[:, 1] *= 1 - .1 * k
    if h['idx'] in (50, 76, 80, 247):
        follow(new[0], all_meshes(parts))
    if h['idx'] == 76:
        hidden(parts, 22, 100)
    if h['idx'] == 253:                                                         # a loose chain the game keeps at its zero point lay under her foot
        parts[0][1][:] = [m for m in parts[0][1] if not m['m'].endswith('material2')]
    if h['idx'] in (31, 251):                                                   # and a scrap of two triangles hung in the air behind the back
        m = parts[0][1][0]; g = T.pieces(m); T.keep(m, m['f'][np.bincount(g)[g] > 2])
    parts[0][1].extend(new)
    return paint(parts, book, {n: rgb(n[len(Z):]) for n in own}) if own else parts


RIGID = (20, 28, 50, 51, 53, 63, 75, 84, 214)


def rigid(parts, h, book):
    """hands, jet packs and back packs that ride one bone in the game: left out by the BO3 fit"""
    new = [extra(os.path.basename(p)[:-4]) for p in sorted(glob.glob(SRC + 'rigid_%d_*.npz' % h['idx']))]; parts[0][1].extend(new)
    base, pics = parts[0][2], {m['m']: rgb('rigid_%d' % h['idx']) for m in new}; mine = T.painted(book, pics)
    return [(b, m, lambda name, own, tex: (base or T.painted(book, {}))(name, own, tex) if name not in pics else mine(name, own, tex)) for b, m, _f in parts]


def vader04(parts, h, book):
    """the sides of his robe show the empty grey-brown ground of the picture: it gets the colour of the cloth"""
    n = Z + 'vader_2004_material2'; a = np.asarray(Image.open(book.picture(book.j['material'][n]['colorMap'])).convert('RGB')).astype(int)
    ground = (a.min(2) > 45) & (a.max(2) < 115) & (a[..., 0] >= a[..., 1]) & (a[..., 1] > a[..., 2] + 3) & (a[..., 0] - a[..., 2] < 26)
    a[ground] = (16, 18, 20)
    return paint(parts, book, {n: Image.fromarray(a.astype(np.uint8))})


def fur(parts, h, book):
    """strips of hanging fur: always the second mesh of the hero. Thin fur is half see-through in the game: a hole only where it is thinner than soft"""
    i = h['idx']; soft = {31: 45, 251: 45, 9: 45, 316: 45}.get(i, 128)
    T.cut(all_meshes(parts)[2 if i == 302 else 1], np.where(layer('fur_%d' % (316 if i == 9 else i)) >= soft, 255, 0), 3)
    return tidy(parts)


# ---------------------------------------------------------------- Empire at War
def same(uv):
    """name of a triangle by its picture places, whatever corner comes first"""
    q = np.round(np.mod(np.asarray(uv, float) + 1e-6, 1) * 2048).astype(int) % 2048
    return [tuple(sorted(map(tuple, t))) for t in q.tolist()]


def eaw(parts, h, book):
    """only the parts the game draws see-through get holes: elsewhere the same layer is shine"""
    d = np.load(SRC + 'eaw_%d.npz' % h['idx']); a, want, stem = layer('eaw_%d' % h['idx']), set(same(d['uv'])), str(d['stem']); out = []
    for m in parts[0][1]:
        f = np.asarray(m['f']).reshape(-1, 3); k = np.array([x in want for x in same(np.asarray(m['u0'])[f])]) if m['m'].lower().endswith(stem) else np.zeros(len(f), bool)
        if k.any():
            c = dict(m); T.keep(c, f[k]); T.cut(c, a, 3); out.append(c)
        if not k.all():
            out.append(T.keep(m, f[~k]) if k.any() else m)
    parts[0][1][:] = out; tidy(parts)
    if h['idx'] == 528:                                                         # robe: everything under the belt that is not a foot or a sleeve
        names = [b[0] for b in parts[0][0]]; no = [names.index(b) for b in names if 'ankle' in b or 'ball' in b or 'wrist' in b or 'elbow' in b]
        for m in all_meshes(parts):
            gown(m, parts[0][0], (m['vp'][:, 2] < 98) & ~np.isin(T.main_bone(m), no), 98)
    return feet(parts, -20) if h['idx'] == 530 else parts


def leia_eaw(parts, h, book):
    """her shawl is a veil the game draws 5 to 30% solid; as a solid sheet it became a white board between the arms, so it is left out. The gown gets soft weights"""
    a, want = layer('eaw_503'), set(same(np.load(SRC + 'eaw_503.npz')['uv'])); names = [b[0] for b in parts[0][0]]; no = [names.index(b) for b in names if any(x in b for x in ('ankle', 'ball', 'wrist', 'elbow'))]
    for m in all_meshes(parts):
        g = T.pieces(m); s = T.seen(np.where(a > 100, 255, 0), np.asarray(m['u0'], float), m['f']) < .3; s &= np.array([x in want for x in same(np.asarray(m['u0'])[m['f']])]); T.keep(m, m['f'][(np.bincount(g, s) / np.bincount(g))[g] < .5])
        gown(m, parts[0][0], (m['vp'][:, 2] < 98) & ~np.isin(T.main_bone(m), no), 98)
    return tidy(parts)


def magnaguard(parts, h, book):
    return feet(parts, 30)


def ig88(parts, h, book):
    """the thighs end 8 cm under the hip: they are made longer"""
    names = [b[0] for b in parts[0][0]]; legs = [names.index(x) for x in ('j_hip_le', 'j_hip_ri')]
    for m in all_meshes(parts):
        z = m['vp'][:, 2]; k = np.isin(T.main_bone(m), legs) & (z > 47)
        m['vp'][:, 2] = np.where(k, 47 + (z - 47) * 1.2, z)
    return parts


# ---------------------------------------------------------------- pictures with real holes in Jedi Academy and Republic Heroes (robes and arms there: the layer is only a colour mask)
HAS_HOLES = ('jaden_teeth', 'jaden_f_teeth', 'tavion_feathers', 'boba_boba_alpha', 'boba_boba_larmalpha', 'ahsoka_head_ds')


def holes(parts, h, book):
    for m in all_meshes(parts):
        if m['m'].endswith(HAS_HOLES):
            T.cut(m, T.alpha(book, m['m']), 3)
    return tidy(parts)


def chain(*fs):
    def f(parts, h, book):
        for g in fs:
            parts = g(parts, h, book)
        return parts
    return f


FIX = {}
for _f, _ids in ((bounty, BH), (kota, (137,)), (juno, (138,)), (maris, (140,)), (shaakti, (141,)), (vader, (142,)), (kit, (252,)), (torn, (260, 263)), (boba2, (267,)), (leia2, (273,)), (magnaguard, (292,)), (vader04, (303,)), (ig88, (485,)),
                 (leia_eaw, (503,)), (cloth, CLOTH), (rigid, RIGID), (fur, (9, 31, 250, 251, 302, 316)), (eaw, (478, 479, 528, 530, 533, 535)), (holes, (145, 149, 153, 215, 276))):
    for _i in _ids:
        FIX[_i] = chain(FIX[_i], _f) if _i in FIX else _f
