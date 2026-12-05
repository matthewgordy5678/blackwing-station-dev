r"""bo3_gun_fx.py (12-04): shot effects for the BO3 guns as glowing models in one small BO7 zone (bw_guns_fx). BO3's own effect files cannot be read,
BO7 has no Thunder Gun and no Wunderwaffe, so these are made by us after BO3's look:
  bw_fx_zap_<length><a|b>    Wunderwaffe: a piece of lightning along x
  bw_fx_air_<1..7>           Thunder Gun: the ring of air that runs away from the gun (no lightning)
  bw_fx_flash_<colour>       the light at the muzzle: y = guns, g / r = Ray Gun, b = Wunderwaffe, w = Thunder Gun
The script (bo3_guns_template.gsc) puts them up for a moment. Writes only into --out.

  py -3.12 tools\bo3_gun_fx.py --out E:\zm_bo7_custom_ff"""
import argparse, json, os, shutil, sys
import numpy as np
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import custom_ff_core as C
FOLDER = 'bw_guns_fx'
LENGTHS = (64, 128, 256, 512)
RINGS = (12, 24, 42, 64, 92, 126, 165)
# colour (as seen), strength of its light (bo3_own_map: .008 = a lit wall)
COL = {'b': ((120, 190, 255), .9), 'k': ((225, 240, 255), 1.6), 'w': ((205, 218, 230), .05), 'y': ((255, 196, 96), .9), 'g': ((90, 255, 80), .9), 'r': ((255, 70, 40), .9)}


def tube(path, rad, sides=4):
    """a thin tube along points -> places, normals, faces"""
    P, N, F = [], [], []
    path = np.asarray(path, float)
    rad = np.broadcast_to(np.asarray(rad, float), (len(path),))
    for i, p in enumerate(path):
        d = path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]
        d /= np.linalg.norm(d) + 1e-9
        a = np.cross(d, (0, 0, 1) if abs(d[2]) < .9 else (0, 1, 0))
        a /= np.linalg.norm(a)
        b = np.cross(d, a)
        for k in range(sides):
            n = a * np.cos(2 * np.pi * k / sides) + b * np.sin(2 * np.pi * k / sides)
            P.append(p + n * rad[i]); N.append(n)
            if i:
                q, r, s = i * sides + k, i * sides + (k + 1) % sides, sides
                F += [(q - s, q, r), (q - s, r, r - s)]
    return np.array(P), np.array(N), np.array(F, np.int64)


def jag(rng, a, b, wild, n):
    """a crooked way from a to b, its ends stay"""
    t = np.linspace(0, 1, n)
    p = np.outer(1 - t, a) + np.outer(t, b)
    p[1:-1] += rng.normal(0, wild, (n - 2, 3)) * (.45, 1, 1)
    return p


def zap(length, seed):
    rng = np.random.default_rng(seed * 1000 + length)
    n = max(5, length // 11)
    core = jag(rng, (0, 0, 0), (length, 0, 0), 3.2, n)
    out = [(tube(core, .34), 'k')]
    for _ in range(2):
        out.append((tube(jag(rng, (0, 0, 0), (length, 0, 0), 5.5, n), .22), 'b'))
    for i in rng.choice(np.arange(1, n - 1), max(1, n // 4), False):           # side branches
        e = core[i] + (rng.uniform(6, 22), *rng.normal(0, 11, 2))
        out.append((tube(jag(rng, core[i], e, 1.6, 5), np.linspace(.22, .04, 5)), 'b'))
    return out


def ring(i):
    """thin broken circles round x: what the pushed air looks like"""
    r, rng, out = RINGS[i], np.random.default_rng(77 + i), []
    thin = np.interp(i, (0, len(RINGS) - 1), (.5, .16))
    for k, (rr, x) in enumerate(((1, 0), (.9, -r * .16), (.74, -r * .3))):
        a = rng.uniform(0, 6.28)
        while a < 6.28 * (1 + .9):
            w = rng.uniform(.25, .9)
            t = np.linspace(a, a + w, 9)
            q = r * rr * rng.uniform(.96, 1.04)
            path = np.stack([np.full(9, x + rng.normal(0, r * .03)), q * np.cos(t), q * np.sin(t)], 1)
            out.append((tube(path, thin * (1 - .25 * k) * np.sin(np.linspace(.12, 3.02, 9)), 3), 'w'))
            a += w + rng.uniform(.1, .5)
    return out


def flash(c):
    """a small star with a long point forward"""
    rng, out = np.random.default_rng(ord(c)), []
    for k in range(9):
        d = np.array((rng.uniform(.3, 1), *rng.normal(0, .45, 2))) * rng.uniform(3, 7)
        out.append((tube([(0, 0, 0), d * .4, d], [.5, .34, .02]), c))
    out.append((tube([(-.5, 0, 0), (3, 0, 0), (12, 0, 0)], [.3, .9, .03], 6), 'k' if c != 'w' else 'w'))
    return out


def models():
    m = {'bw_fx_zap_%d%s' % (n, 'ab'[s]): zap(n, s) for n in LENGTHS for s in (0, 1)}
    m.update({'bw_fx_air_%d' % (i + 1): ring(i) for i in range(len(RINGS))})
    m.update({'bw_fx_flash_' + c: flash(c) for c in 'ygrbw'})
    return m


def spread(p, n):
    """a place on the picture for every point. The pictures are one colour, but BO7 works out from these places how big the picture is on the model and
    crashed at the start (live 12-04, exe+a7c48fa) when all of them were the same"""
    a = np.abs(n).argmax(1)
    q = np.stack([np.where(a == 0, p[:, 1], p[:, 0]), np.where(a == 2, p[:, 1], p[:, 2])], 1)
    return (q / 16 + np.random.default_rng(5).uniform(-.02, .02, q.shape)).astype(np.float32)


def build(out, log=print):
    work = os.path.join(out, '_work_' + FOLDER)
    shutil.rmtree(work, ignore_errors=True)
    tex = os.path.join(work, 'textures')
    os.makedirs(tex)

    def flat(n, c):
        p = os.path.join(tex, n + '.png')
        Image.new('RGBA', (64, 64), tuple(c) + (255,)).save(p)
        return p
    nrm, gls, occ = flat('nrm', (128, 128, 255)), flat('gls', (40, 40, 40)), flat('occ', (255, 255, 255))
    rows, refs, power = [], {}, {}
    for k, (c, s) in COL.items():
        n, a, e = C.material_name(FOLDER, 'glow_' + k), flat('col_' + k, [x // 3 for x in c]), flat('emi_' + k, c)
        rows.append({'name': n, 'alpha': 'opaque', 'techset': C.TECHSET, 'albedo': {'path': a}, 'normal': {'path': nrm, 'encoding': 'xy'},
                     'roughness': {'path': gls, 'channel': 'r', 'invert': True}, 'occlusion': {'path': occ, 'channel': 'r'}, 'emissive': {'path': e}})
        refs[n], power[n] = {'albedo': a, 'normal': nrm}, s
    infos = []
    for name, parts in models().items():
        surfs = []
        for k in sorted({c for _t, c in parts}):
            P, N, F, o = [], [], [], 0
            for (p, n, f), c in parts:
                if c == k:
                    P.append(p); N.append(n); F.append(f + o)
                    o += len(p)
            P, N, F = np.concatenate(P).astype(np.float32), np.concatenate(N).astype(np.float32), np.concatenate(F)
            F, _t = C.orient_faces(P, N, F)
            surfs += [(P[i], N[i], spread(P[i], N[i]), f, C.material_name(FOLDER, 'glow_' + k)) for i, f in C.split_surface(len(P), F)]
        cast = os.path.join(work, name + '.cast')
        C.write_cast(cast, name, surfs, {s[4]: refs[s[4]] for s in surfs})
        al = np.concatenate([s[0] for s in surfs])
        infos.append({'name': name, 'source': 'made by bo3_gun_fx.py', 'cast': cast, 'radius': float(np.linalg.norm(al, axis=1).max()), 'placement': None,
                      'surfaces': len(surfs), 'verts': len(al), 'tris': sum(len(s[3]) for s in surfs), 'turned': 0})
    side = os.path.join(work, 'materials.json')
    with open(side, 'w', encoding='utf-8') as f:
        json.dump({'materials': rows}, f, indent=1)
    lk, was = C.linker_exe(), C.MATERIAL_PATCH
    C.MATERIAL_PATCH = lambda name, b: C.glow_strength(power[name])(name, b)
    try:
        ff, _p = C.linker_build(lk, C.linker_profile(lk), 'kmod_' + FOLDER, side, infos, os.path.join(work, 'build'), log)
    finally:
        C.MATERIAL_PATCH = was
    mod, _g = C.write_mod(out, FOLDER, ff, 'kmod_' + FOLDER, infos, {'gsc': 'none', 'name': 'BO3 guns: shot effects', 'author': 'Blackwing', 'source_label': 'made by us after the look of BO3'}, [], log=log)
    shutil.rmtree(os.path.join(work, 'build'), ignore_errors=True)
    return mod


if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--out', default=r'E:\zm_bo7_custom_ff')
    print(build(a.parse_args().out))
