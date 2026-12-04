r"""map_look_to_ff.py (12-04): a real LOOK of its own for every Map Maker map in BO7. The Map Maker pack gives the solid invisible walls, doors, perks
and zombies; this tool gives the floors, walls, ceilings, beams and doors that you see.

  py -3.12 tools\map_look_to_ff.py own  data\maps\<map>.json [--theme station] [--wall my.png --floor my.png ...]
        a NEW map: the rooms you drew get their own shapes. Themes: station, bunker, castle, cabin, lab. Own pictures may replace any of them.
  py -3.12 tools\map_look_to_ff.py real data\maps\<map>.json --glb <maps\zm_x.glb> [--levels 0 1]
        a map that was IMPORTED out of BO3: the original BO3 geometry stands exactly where its solid walls are, level by level.

Writes zones + one script into --out. Needs the Stock Mod Zones loader and the BO7 Linker, like the other bo3_*_to_ff tools. Never starts the game,
never installs. Shapes only: solid walls and zombie paths come from the Map Maker pack of the same map."""
import argparse, json, os, re, shutil, sys
import numpy as np
from PIL import Image, ImageFilter
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo3_map_room_to_ff as R
C = R.C
PARTS = ('wall', 'floor', 'ceiling', 'trim', 'door')
TILE = {'wall': 128.0, 'floor': 128.0, 'ceiling': 128.0, 'trim': 64.0, 'door': 96.0}            # inches one picture covers
# part: (pattern, colour, columns, rows, line width, roughness 0..1)
THEMES = {
    'station': {'wall': ('panel', (92, 98, 106), 2, 2, 5, .45), 'floor': ('grate', (58, 61, 66), 4, 4, 5, .5), 'ceiling': ('panel', (70, 74, 80), 1, 4, 5, .5),
                'trim': ('plain', (150, 110, 40), 1, 1, 0, .45), 'door': ('panel', (128, 44, 34), 1, 3, 6, .4)},
    'bunker': {'wall': ('concrete', (124, 122, 114), 1, 2, 4, .85), 'floor': ('concrete', (96, 94, 88), 1, 1, 3, .8), 'ceiling': ('concrete', (110, 108, 102), 2, 1, 4, .85),
               'trim': ('plain', (70, 78, 62), 1, 1, 0, .6), 'door': ('panel', (74, 84, 62), 1, 2, 7, .5)},
    'castle': {'wall': ('brick', (116, 108, 98), 4, 6, 4, .9), 'floor': ('brick', (92, 88, 84), 3, 3, 4, .85), 'ceiling': ('plank', (74, 54, 38), 5, 1, 3, .75),
               'trim': ('plank', (62, 44, 30), 2, 1, 3, .7), 'door': ('plank', (88, 60, 36), 5, 1, 4, .7)},
    'cabin': {'wall': ('plank', (124, 88, 56), 1, 7, 3, .75), 'floor': ('plank', (98, 68, 44), 6, 1, 3, .65), 'ceiling': ('plank', (108, 78, 52), 5, 1, 3, .8),
              'trim': ('plank', (72, 50, 32), 2, 1, 3, .7), 'door': ('plank', (66, 78, 60), 5, 1, 4, .7)},
    'lab': {'wall': ('brick', (196, 202, 200), 8, 8, 2, .25), 'floor': ('check', (150, 156, 156), 4, 4, 2, .3), 'ceiling': ('panel', (206, 208, 204), 2, 2, 4, .7),
            'trim': ('plain', (60, 96, 104), 1, 1, 0, .4), 'door': ('panel', (176, 182, 184), 1, 2, 5, .3)}}


# ---------------------------------------------------------------------------------------------------------------- pictures
def noise(n, seed, octaves=5):
    """cloudy noise -1..1 that can be repeated"""
    g, out, amp = np.random.default_rng(seed), np.zeros((n, n), np.float32), 1.0
    for k in range(octaves):
        s = 4 << k
        a = g.standard_normal((s, s)).astype(np.float32)
        a = np.pad(a, 2, mode='wrap')
        im = Image.fromarray(a).resize((n * (s + 4) // s,) * 2, Image.BICUBIC)
        o = 2 * n // s
        out += amp * np.asarray(im)[o:o + n, o:o + n]
        amp *= 0.55
    return out / np.abs(out).max()


def picture(spec, seed, n=1024):
    """-> colour (n, n, 3) 0..1, height (n, n), gloss (n, n) 0..1"""
    kind, rgb, cols, rows, line, rough = spec
    y, x = np.mgrid[0:n, 0:n].astype(np.float32)
    cloud, fine = noise(n, seed), np.random.default_rng(seed + 1).standard_normal((n, n)).astype(np.float32)
    h, shade = np.zeros((n, n), np.float32), np.ones((n, n), np.float32)
    r = np.floor(y / n * rows)
    xs = (x + (n / cols / 2) * (r % 2)) % n if kind == 'brick' else x
    c = np.floor(xs / n * cols)
    dx, dy = np.abs((xs / n * cols) % 1 - .5) * 2, np.abs((y / n * rows) % 1 - .5) * 2
    edge = np.minimum((1 - dx) * n / cols / 2, (1 - dy) * n / rows / 2) if kind != 'plain' else np.full((n, n), 99, np.float32)
    if kind == 'plank' and cols > rows:
        edge = (1 - dx) * n / cols / 2
    elif kind == 'plank':
        edge = (1 - dy) * n / rows / 2
    cell = np.random.default_rng(seed + 2).standard_normal((rows + 1, cols + 1)).astype(np.float32)[r.astype(int), c.astype(int)]
    in_ = np.clip((edge - line / 2) / max(line, 1), 0, 1)
    h += in_ * 1.0
    if kind == 'plank':
        along, across = (y, x) if cols > rows else (x, y)
        g = np.sin(across / n * 2 * np.pi * 26 + cloud * 9 + cell * 9) * (.5 + .5 * np.clip(noise(n, seed + 5) + .3, 0, 1)) + .25 * fine
        shade += 0.10 * g + 0.10 * cell
        h += 0.12 * g
    elif kind == 'brick':
        shade += 0.13 * cell + 0.12 * cloud
        h += 0.25 * cloud + 0.05 * fine
    elif kind == 'concrete':
        shade += 0.16 * cloud + 0.03 * fine
        h += 0.10 * cloud + 0.05 * fine
        for px, py in ((.12, .12), (.88, .12), (.12, .88), (.88, .88)):                     # holes of the form ties
            d = np.hypot(x / n - px, y / n - py) * n
            h -= np.clip(1 - d / 14, 0, 1) * 2
    elif kind == 'panel':
        shade += 0.07 * cell + 0.08 * cloud + 0.02 * fine
        rv = np.hypot(dx - .93, dy - .93) * n / max(cols, rows) / 2                          # rivets in the corners
        h += np.clip(1 - rv / 7, 0, 1) * 1.2
        shade *= 1 - 0.18 * np.clip(1 - edge / 40, 0, 1)
    elif kind == 'grate':
        k = np.abs(np.sin((x + y) / n * np.pi * 16)) * (np.floor((x / n * 16)) % 2) + np.abs(np.sin((x - y) / n * np.pi * 16)) * (1 - np.floor((x / n * 16)) % 2)
        h += (k > .86) * 0.6
        shade += 0.08 * cloud + 0.12 * (k > .86)
    elif kind == 'check':
        shade += np.where((r + c) % 2 > 0, 0.12, -0.45) + 0.04 * cloud
    else:
        shade += 0.10 * cloud + 0.03 * fine
    shade *= 0.35 + 0.65 * in_
    shade *= 1 - 0.22 * np.clip(noise(n, seed + 3) - .15, 0, 1)                             # dirt
    col = np.clip(np.array(rgb, np.float32) / 255 * 1.25 * shade[..., None], 0, 1)
    gloss = np.clip(1 - rough - 0.15 * cloud, 0.03, 0.95) * (0.4 + 0.6 * in_)
    return col, h, gloss


def save_material(own, part, spec, own_picture, tex, seed, n=1024):
    if own_picture:
        im = Image.open(own_picture).convert('RGB').resize((n, n), Image.LANCZOS)
        col = np.asarray(im, np.float32) / 255
        h = np.asarray(im.convert('L').filter(ImageFilter.GaussianBlur(1.5)), np.float32) / 255 * 1.2
        gloss = np.full((n, n), 1 - spec[5], np.float32)
    else:
        col, h, gloss = picture(spec, seed, n)
    gx, gy = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 2.2, (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 2.2
    k = 1 / np.sqrt(gx * gx + gy * gy + 1)
    nrm = np.dstack([-gx * k, gy * k, k])
    f = {x: os.path.join(tex, own + s) for x, s in (('a', '_col.png'), ('n', '_nrm.png'), ('g', '_gls.png'), ('o', '_occ.png'))}
    u8 = lambda a: np.clip(a * 255, 0, 255).astype(np.uint8)
    one = np.full((n, n, 1), 255, np.uint8)
    Image.fromarray(np.dstack([u8(col), one])).save(f['a'])
    Image.fromarray(np.dstack([u8(nrm * .5 + .5), one])).save(f['n'])
    Image.fromarray(np.dstack([u8(gloss)] * 3 + [one])).save(f['g'])
    Image.fromarray(np.dstack([u8(np.clip(.55 + .45 * h, 0, 1))] * 3 + [one])).save(f['o'])
    return ({'name': own, 'alpha': 'opaque', 'techset': C.TECHSET, 'albedo': {'path': f['a']}, 'normal': {'path': f['n'], 'encoding': 'xy'},
             'roughness': {'path': f['g'], 'channel': 'r', 'invert': True}, 'occlusion': {'path': f['o'], 'channel': 'r'}}, {'albedo': f['a'], 'normal': f['n']})


# ------------------------------------------------------------------------------------------------------------------ shapes
class Mesh:
    """flat faces, each with its picture laid on in inches, cut into squares of at most STEP so BO7's light per point works"""
    STEP = 128.0

    def __init__(self):
        self.p = {}

    def face(self, part, o, u, v, lu, lv):
        """a rectangle from corner o along the unit vectors u, v. It looks towards cross(u, v)"""
        o, u, v = (np.asarray(a, float) for a in (o, u, v))
        n, s = np.cross(u, v), TILE[part]
        a0, b0 = float(o @ u), float(o @ v)
        ca, cb = self._cuts(a0, lu), self._cuts(b0, lv)
        for a, a2 in zip(ca, ca[1:]):
            for b, b2 in zip(cb, cb[1:]):
                q = np.array([o + u * (x - a0) + v * (y - b0) for x, y in ((a, b), (a2, b), (a2, b2), (a, b2))])
                uv = np.array([[x / s, -y / s] for x, y in ((a, b), (a2, b), (a2, b2), (a, b2))])
                uv -= np.floor(uv.min(0) + 1e-6)
                P, N, U, F = self.p.setdefault(part, ([], [], [], []))
                k = 4 * len(P)
                P.append(q); N.append(np.repeat(n[None], 4, 0)); U.append(uv); F.append([[k, k + 1, k + 2], [k, k + 2, k + 3]])

    @classmethod
    def _cuts(cls, a, l):
        e = a + l
        m = np.arange(np.floor(a / cls.STEP) + 1, np.ceil(e / cls.STEP)) * cls.STEP
        return [a] + [float(x) for x in m if a + .5 < x < e - .5] + [e]

    def box(self, part, c, h, yaw=0.0, sides='xXyYzZ'):
        """small letter = the side that looks down the axis"""
        t = np.radians(yaw)
        X, Y, Z = np.array([np.cos(t), np.sin(t), 0]), np.array([-np.sin(t), np.cos(t), 0]), np.array([0, 0, 1.0])
        c, (hx, hy, hz) = np.asarray(c, float), h
        at = lambda a, b, d: c + X * a * hx + Y * b * hy + Z * d * hz
        for s, o, u, v, lu, lv in (('X', at(1, -1, -1), Y, Z, 2 * hy, 2 * hz), ('x', at(-1, 1, -1), -Y, Z, 2 * hy, 2 * hz),
                                   ('Y', at(1, 1, -1), -X, Z, 2 * hx, 2 * hz), ('y', at(-1, -1, -1), X, Z, 2 * hx, 2 * hz),
                                   ('Z', at(-1, -1, 1), X, Y, 2 * hx, 2 * hy), ('z', at(-1, 1, -1), X, -Y, 2 * hx, 2 * hy)):
            if s in sides and lu > .1 and lv > .1:
                self.face(part, o, u, v, lu, lv)

    def surfaces(self, names):
        out = []
        for part, (P, N, U, F) in self.p.items():
            P, N, U, F = np.concatenate(P).astype('f4'), np.concatenate(N).astype('f4'), np.concatenate(U).astype('f4'), np.array(F, np.int64).reshape(-1, 3)
            F, _n = C.orient_faces(P, N, F)
            out += [(P[o], N[o], U[o], f, names[part]) for o, f in C.split_surface(len(P), F)]
        return out


OPEN = re.compile(r'courtyard|yard|dock|garden|street|roof|outside|square|field', re.I)
LIFT = 2.5                                                                         # the floor lies a little over BO7's own ground


def room_mesh(proj, r, sky=()):
    """floor, ceiling with beams, walls with base and cornice, pillars"""
    b, m = r['bounds'], Mesh()
    x0, y0, x1, y1, fz = b['x0'], b['y0'], b['x1'], b['y1'], b['floor_z']
    way = r['id'].startswith('way_')
    top = min(b['ceiling_z'], fz + 640)
    cz = min(top, fz + 208) if way else top
    m.face('floor', (x0, y0, fz + LIFT), (1, 0, 0), (0, 1, 0), x1 - x0, y1 - y0)
    opened = r['id'] in sky or OPEN.search(r.get('name', '')) and not way
    if not opened:
        m.face('ceiling', (x0, y1, cz), (1, 0, 0), (0, -1, 0), x1 - x0, y1 - y0)
        if way and top - cz > 4:                                                         # the wall goes on over a corridor
            m.box('wall', ((x0 + x1) / 2, (y0 + y1) / 2, (cz + top) / 2), ((x1 - x0) / 2, (y1 - y0) / 2, (top - cz) / 2), sides='xXyYZ')
        if not way:
            along = x1 - x0 >= y1 - y0                                              # beams across the short side
            L, k = (x1 - x0, x0) if along else (y1 - y0, y0)
            n = max(1, int(L // 256))
            for i in range(n):
                t = k + L * (i + .5) / n
                c, h = ((t, (y0 + y1) / 2, cz - 8), (8, (y1 - y0) / 2, 8)) if along else (((x0 + x1) / 2, t, cz - 8), ((x1 - x0) / 2, 8, 8))
                m.box('trim', c, h, sides='xXyYz')
    for w in proj['walls']:
        if w.get('room') != r['id'] or w.get('purpose') == 'door':
            continue
        (cx, cy, wz), (hx, hy, hz) = w['center'], w['half']
        lo, hi = max(wz - hz, fz - 8), min(wz + hz, top)
        if hi - lo < 8:
            continue
        m.box('wall', (cx, cy, (lo + hi) / 2), (hx, hy, (hi - lo) / 2), w.get('yaw', 0), 'xXyYZ')
        fs = w.get('floor_side')
        if not fs or w.get('yaw', 0) % 90 or lo > fz + 24 or hi < fz + 100 or not isinstance(fs, (list, tuple)):
            continue
        ax, sg = int(fs[0]), int(fs[1])                                             # the side where the room is: base, cornice, pillars
        half, mid = (hy, cy) if ax else (hx, cx)
        ln, lc = (hx, cx) if ax else (hy, cy)
        face = mid + sg * half
        rl, rh = (x0, x1) if ax else (y0, y1)
        a, z = max(lc - ln, rl), min(lc + ln, rh)
        if z - a < 16:
            continue

        def strip(a_, z_, z0, z1, out):
            q, d = ((a_ + z_) / 2, (z_ - a_) / 2), out / 2
            c = (q[0], face + sg * d, (z0 + z1) / 2) if ax else (face + sg * d, q[0], (z0 + z1) / 2)
            h = (q[1], d, (z1 - z0) / 2) if ax else (d, q[1], (z1 - z0) / 2)
            m.box('trim', c, h, sides='xXyYzZ')
        strip(a, z, fz, fz + 10, 2)
        if not way and not opened:
            strip(a, z, hi - 10, hi, 3)
        if not way and z - a > 256:
            n = int((z - a) // 256)
            for i in range(n + 1):
                t = a + 8 + (z - a - 16) * i / n
                strip(t - 7, t + 7, fz, hi, 5)
    return m


def door_mesh(w):
    m, (hx, hy, hz) = Mesh(), w['half']
    m.box('door', w['center'], w['half'], w.get('yaw', 0), 'xXyYZ')
    t = (2, hy + 2, 4) if hx < hy else (hx + 2, 2, 4)
    for z in (.45, -.45):                                                            # two bars over the door
        m.box('trim', (w['center'][0], w['center'][1], w['center'][2] + hz * z), (hx + 2 if hx < hy else hx, hy if hx < hy else hy + 2, t[2]), w.get('yaw', 0), 'xXyYzZ')
    return m


def own_look(proj, out, theme='station', pics=None, sky=(), folder=None, log=print):
    if theme not in THEMES:
        raise C.BadInput('theme: one of ' + ', '.join(THEMES))
    key = re.sub(r'^imp_', '', proj['map'])
    folder = folder or ('bw_look_' + key)[:48]
    C.check_folder_name(folder)
    work = os.path.join(out, '_work_' + folder)
    shutil.rmtree(work, ignore_errors=True)
    tex = os.path.join(work, 'textures')
    os.makedirs(tex)
    rows, refs, names = [], {}, {}
    for i, part in enumerate(PARTS):
        own = names[part] = C.material_name(folder, part)
        row, refs[own] = save_material(own, part, THEMES[theme][part], (pics or {}).get(part), tex, 100 + i)
        rows.append(row)
    side = os.path.join(work, 'materials.json')
    with open(side, 'w', encoding='utf-8') as f:
        json.dump({'materials': rows}, f, indent=1)
    infos, place = [], []

    def add(name, mesh, mid, door=''):
        ss = [(p - np.array(mid, 'f4'), n, u, f, k) for p, n, u, f, k in mesh.surfaces(names)]
        if not ss:
            return
        c = os.path.join(work, name + '.cast')
        C.write_cast(c, name, ss, {s[4]: refs[s[4]] for s in ss})
        infos.append({'name': name, 'source': proj['map'], 'cast': c, 'radius': max(float(np.linalg.norm(s[0], axis=1).max()) for s in ss), 'placement': None,
                      'surfaces': len(ss), 'verts': sum(len(s[0]) for s in ss), 'tris': sum(len(s[3]) for s in ss), 'turned': 0})
        place.append((name, [a - b for a, b in zip(mid, proj['anchor_bo3'])], door, infos[-1]['radius']))
    for i, r in enumerate(proj['rooms']):
        b = r['bounds']
        add('%s_r%02d' % (folder, i), room_mesh(proj, r, sky), [(b['x0'] + b['x1']) / 2, (b['y0'] + b['y1']) / 2, b['floor_z']])
    for i, w in enumerate(w for w in proj['walls'] if w.get('purpose') == 'door'):
        add('%s_d%02d' % (folder, i), door_mesh(w), w['center'], w['targetname'])
    log('%d rooms, %d doors, %d models, %d triangles' % (len(proj['rooms']), sum(bool(p[2]) for p in place), len(infos), sum(i['tris'] for i in infos)))
    zone, lk = 'kmod_' + folder, C.linker_exe()
    ff, _p = C.linker_build(lk, C.linker_profile(lk), zone, side, infos, os.path.join(work, 'build'), log)
    mod, _g = C.write_mod(out, folder, ff, zone, infos, {'gsc': 'none', 'name': 'Look of %s (%s)' % (proj.get('title') or proj['map'], theme), 'author': 'Blackwing',
                                                        'source_label': 'own shapes and pictures, made by map_look_to_ff.py'}, [], log=log)
    only_on(mod, proj['bo7map'])
    shutil.rmtree(os.path.join(work, 'build'), ignore_errors=True)
    return [mod], place


def only_on(mod, host):
    p = os.path.join(mod, 'mod.json')
    with open(p, encoding='utf-8') as f:
        j = json.load(f)
    j['zone_maps'] = [host]
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(j, f, indent=4)


# ------------------------------------------------------------------------------------------------- original BO3 look on an imported map
def moves(proj):
    """{level: how far the import moved it from its BO3 place}: project = BO3 + move"""
    im = proj.get('import') or {}
    lv = im.get('levels')
    if not isinstance(lv, list):
        return {l: np.zeros(3) for l in {r.get('level', 0) for r in proj['rooms']}}
    out = {i: np.array(l.get('offset') or (0, 0, 0), float) for i, l in enumerate(lv)}
    for row in (im.get('level_fit') or {}).get('levels', []):
        m = re.match(r'moved (-?[\d.]+) (-?[\d.]+) (-?[\d.]+)', str(row[4]))
        if m:
            out[row[0]] = out.get(row[0], np.zeros(3)) + np.array([float(x) for x in m.groups()])
    return out


def fits(mp, rooms, mv, tol=14):
    """part of the rooms' places that have an original BO3 floor at the right height (proof that the move is right)"""
    pts = np.array([[b['x0'] + (b['x1'] - b['x0']) * a, b['y0'] + (b['y1'] - b['y0']) * c, b['floor_z']] for b in (r['bounds'] for r in rooms)
                    for a in (.25, .5, .75) for c in (.25, .5, .75)]) - mv
    hit = np.zeros(len(pts), bool)
    for nd in mp.j['nodes']:
        if 'mesh' not in nd or not nd.get('name', '').startswith(('world', 'terrain', 'brushmodel')):
            continue
        M = R.matrix(nd)
        for q in mp.j['meshes'][nd['mesh']]['primitives']:
            a = mp.j['accessors'][q['attributes']['POSITION']]
            cs = np.array([[x, y, z] for x in (a['min'][0], a['max'][0]) for y in (a['min'][1], a['max'][1]) for z in (a['min'][2], a['max'][2])]) @ M[:3, :3].T + M[:3, 3]
            lo, hi = cs.min(0) - tol, cs.max(0) + tol
            c = np.flatnonzero(~hit & ((pts >= lo) & (pts <= hi)).all(1))
            if not len(c):
                continue
            v = mp.acc(q['attributes']['POSITION']) @ M[:3, :3].T + M[:3, 3]
            T = v[mp.acc(q['indices']).reshape(-1, 3).astype(np.int64)]
            for i in c:
                p = pts[i]
                t = T[((T.min(1) <= p + (0, 0, tol)) & (T.max(1) >= p - (0, 0, tol))).all(1)]
                if not len(t):
                    continue
                e1, e2, d = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0], p - t[:, 0]
                k = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
                ok = np.abs(k) > 1e-6
                k = np.where(ok, k, 1)
                u, w = (d[:, 0] * e2[:, 1] - d[:, 1] * e2[:, 0]) / k, (e1[:, 0] * d[:, 1] - e1[:, 1] * d[:, 0]) / k
                z = t[:, 0, 2] + u * e1[:, 2] + w * e2[:, 2]
                hit[i] = bool((ok & (u >= -.01) & (w >= -.01) & (u + w <= 1.01) & (np.abs(z - p[2]) < tol)).any())
    return float(hit.mean()) if len(hit) else 0.0


def pieces(mp, boxes, lo, hi, tris, most, detail, edge):
    """a big level -> at most `most` boxes, cut where the triangles are. Only what is near a room counts"""
    import bo3_whole_map_to_ff as W
    c, n = W.triangles(mp, detail=detail)
    P, k = (c + .5) * W.CELL, np.zeros(len(c), bool)
    for b in boxes:
        k |= ((P[:, :2] >= b[:2] - edge - W.CELL) & (P[:, :2] <= b[3:5] + edge + W.CELL)).all(1)
    k &= (P[:, 2] >= lo[2] - W.CELL) & (P[:, 2] <= hi[2] + W.CELL)
    c, n = c[k], n[k]
    if not n.sum():
        return [(lo, hi)]
    for side in (6144, 8192, 12288, 16384, 1 << 20):
        ps = W.split(c, n, max(tris * 1.5, n.sum() / most * 1.1), side)
        if len(ps) <= most:
            break
    return [(np.maximum(q.min(0) * W.CELL, lo).astype(float), np.minimum((q.max(0) + 1) * W.CELL, hi).astype(float)) for q, _n in ps]


def real_look(proj, glb, out, levels=None, tris=420000, cap=512, nmat=260, edge=120, up=300, least=0.5, detail=2, most=1, folder=None, plan_only=False, hd=0, log=print):
    """hd = 1024 or 2048: every zone gets a second one with sharper pictures. The match starts with the original, bw_look_hd 1 (F7 menu) switches"""
    key = re.sub(r'^imp_', '', proj['map'])
    folder, mp, mv = folder or ('bw_real_' + key)[:46], R.Map(glb), moves(proj)
    mods, place, rep = [], [], []
    for l in sorted({r.get('level', 0) for r in proj['rooms']}):
        if levels and l not in levels:
            continue
        rooms = [r for r in proj['rooms'] if r.get('level', 0) == l]
        if l not in mv:
            rep.append({'level': l, 'rooms': len(rooms), 'floor_found': 0.0, 'bo3_box': [0] * 6, 'move': None, 'skipped': 'the import does not say where this level came from'})
            continue
        f = fits(mp, rooms, mv[l])
        B = np.array([[r['bounds'][k] for k in ('x0', 'y0', 'floor_z', 'x1', 'y1', 'ceiling_z')] for r in rooms], float)
        lo, hi = B[:, :3].min(0) - mv[l] - (edge, edge, 60), B[:, 3:].max(0) - mv[l] + (edge, edge, 0)
        hi[2] = max(hi[2], lo[2] + 60 + up)
        rep.append({'level': l, 'rooms': len(rooms), 'floor_found': round(f, 2), 'bo3_box': [round(float(x)) for x in (*lo, *hi)], 'move': mv[l].tolist()})
        log('level %d: %d rooms, original floor found under %d%% of them, BO3 box %s' % (l, len(rooms), 100 * f, rep[-1]['bo3_box']))
        if f < least:
            rep[-1]['skipped'] = 'the original floor is not where the import says'
            continue
        if plan_only:
            continue
        low = float(B[:, 2].min() - mv[l][2])
        boxes = [(lo, hi)] if most < 2 else pieces(mp, [b - np.tile(mv[l], 2) for b in B], lo, hi, tris, most, detail, edge)
        rep[-1]['pieces'] = len(boxes)
        for i, (lo, hi) in enumerate(boxes):
            org = np.round((lo + hi) / 2)
            org[2] = np.round(low)
            fo = '%s_%02d' % (folder, l) + ('abcdefghijklmnopqrstuvwxyz'[i] if len(boxes) > 1 else '')
            mods.append(R.build(glb, fo, lo, hi, org, out, tris, nmat, cap, shown='%s level %d' % (proj.get('title') or key, l), maps=(proj['bo7map'],), detail=detail, log=log))
            shutil.rmtree(os.path.join(out, '_work_' + fo), ignore_errors=True)
            if hd:
                mods.append(R.build(glb, fo + '_hd', lo, hi, org, out, tris, nmat, hd, shown='%s level %d, sharper' % (proj.get('title') or key, l), maps=(proj['bo7map'],), detail=detail, sharp=True, log=log))
                shutil.rmtree(os.path.join(out, '_work_' + fo + '_hd'), ignore_errors=True)
            with open(os.path.join(out, fo, 'bw_models.json'), encoding='utf-8') as g:
                mine = [(m['name'], (org + mv[l] - np.array(proj['anchor_bo3'])).tolist(), '', float(np.linalg.norm(hi[:2] - lo[:2]) / 2)) for m in json.load(g)['models']]
            with open(os.path.join(out, fo, 'place.json'), 'w') as g:
                json.dump(mine, g, indent=0)
            place += mine
    return mods, place, rep


# ------------------------------------------------------------------------------------------------------------------ script
def script(proj, place, show=3000, original=False):
    """puts the look at the place of the Map Maker pack of the same map. No literal 0: Kronos rule"""
    k, t = proj['map'], 'bw_lk'
    num = lambda v: (lambda q: 'level.bw_lk_z - %s' % -q if q < 0 else 'level.bw_lk_z' if q == 0 else str(q))(round(v, 1) if round(v, 1) % 1 else int(round(v)))
    L = ['// zm_blackwing_look_%s.gsc - GENERATED by tools/map_look_to_ff.py: the look of the Map Maker map "%s".' % (k, proj.get('title') or k),
         '// Solid walls, doors and zombies come from zm_blackwing_import_%s.gsc. Without that script or without the zones nothing happens.' % k,
         '// Dvars: bw_look_st (status), bw_look_lift (inches up), bw_look_props 1 = keep the BO7 stand-in props.', '', 'autoexec bw_lk_init()', '{', '    level thread bw_lk_main();', '}', '', 'bw_lk_main()', '{',
         '    level endon("game_ended");', '    level.bw_lk_z = int("0");',
         '    while (!isdefined(level.gp_%s_anchored) || level.gp_%s_anchored < 1 || !isdefined(level.gp_%s_base))' % (k, k, k), '    {', '        wait 1;', '    }',
         '    level.bw_lk_o = level.gp_%s_base + (level.bw_lk_z, level.bw_lk_z, getdvarfloat("bw_look_lift", level.bw_lk_z));' % k,
         '    level.bw_lk_m = [];', '    level.bw_lk_hd = "0";', '    level.bw_lk_no = level.bw_lk_z;', '    bw_lk_rows();',
         '    setdvar("bw_look_st", "models " + level.bw_lk_m.size + " missing " + level.bw_lk_no);', '    while (true)', '    {', '        if (getdvar("bw_look_hd", "0") != level.bw_lk_hd)', '        {', '            bw_lk_sharp();', '        }',
         '        level.bw_lk_b = "";', '        if (isdefined(level.gp_%s_ip_bought))' % k, '        {', '            level.bw_lk_b = " " + level.gp_%s_ip_bought + " ";' % k, '        }',
         '        for (level.bw_lk_i = level.bw_lk_z; level.bw_lk_i < level.bw_lk_m.size; level.bw_lk_i++)', '        {', '            bw_lk_one(level.bw_lk_m[level.bw_lk_i]);', '        }',
         '        wait 0.5;', '    }', '}', '',
         '// a bought door goes, far rooms are hidden', 'bw_lk_one(e)', '{', '    if (!isdefined(e))', '    {', '        return;', '    }',
         '    if (e.bw_lk_d != "" && issubstr(level.bw_lk_b, " " + e.bw_lk_d + " "))', '    {', '        e delete();', '        return;', '    }',
         '    level.bw_lk_n = undefined;', '    foreach (bw_lk_p in level.players)', '    {', '        if (distance2d(bw_lk_p.origin, e.origin) < e.bw_lk_f)', '        {',
         '            level.bw_lk_n = 1;', '        }', '    }', '    if (isdefined(level.bw_lk_n) && !isdefined(e.bw_lk_s))', '    {', '        e.bw_lk_s = 1;', '        e show();', '    }',
         '    else if (!isdefined(level.bw_lk_n) && isdefined(e.bw_lk_s))', '    {', '        e.bw_lk_s = undefined;', '        e hide();', '    }', '}', '',
         '// the same models with sharper pictures, when they were built (folder_hd_01 for folder_01)', 'bw_lk_sharp()', '{',
         '    level.bw_lk_hd = getdvar("bw_look_hd", "0");', '    level.bw_lk_k = level.bw_lk_z;', '    foreach (bw_lk_e3 in level.bw_lk_m)', '    {', '        if (!isdefined(bw_lk_e3))', '        {', '            continue;', '        }',
         '        level.bw_lk_nm = bw_lk_e3.bw_lk_name;', '        if (level.bw_lk_hd == "1")', '        {',
         '            level.bw_lk_nm = getsubstr(level.bw_lk_nm, level.bw_lk_z, level.bw_lk_nm.size - 3) + "_hd" + getsubstr(level.bw_lk_nm, level.bw_lk_nm.size - 3);', '        }',
         '        if (modelexists(level.bw_lk_nm))', '        {', '            bw_lk_e3 setmodel(level.bw_lk_nm);', '            level.bw_lk_k++;', '        }', '    }',
         '    setdvar("bw_look_hd_st", "look " + level.bw_lk_hd + " models " + level.bw_lk_k);', '    foreach (bw_lk_p2 in level.players)', '    {',
         '        if (level.bw_lk_k < 1)', '        {', '            bw_lk_p2 iprintlnbold("No sharper look was built for this map");', '        }',
         '        else if (level.bw_lk_hd == "1")', '        {', '            bw_lk_p2 iprintlnbold("Map look: sharper");', '        }', '        else', '        {', '            bw_lk_p2 iprintlnbold("Map look: original");', '        }', '    }', '}', '',
         'bw_lk_add(name, at, door, far)', '{', '    if (!modelexists(name))', '    {', '        level.bw_lk_no++;', '        return;', '    }',
         '    level.bw_lk_e = spawn("script_model", level.bw_lk_o + at);', '    level.bw_lk_e setmodel(name);', '    level.bw_lk_e notsolid();', '    level.bw_lk_e.bw_lk_d = door;',
         '    level.bw_lk_e.bw_lk_f = far;', '    level.bw_lk_e.bw_lk_name = name;', '    level.bw_lk_e.bw_lk_s = 1;', '    level.bw_lk_m[level.bw_lk_m.size] = level.bw_lk_e;', '    waitframe();', '}', '', 'bw_lk_rows()', '{']
    if original:                                                                    # BO7 stand-in props are in the way of the real ones: invisible, still solid
        i = L.index('bw_lk_rows()')
        g = 'level.gp_%s_ip_' % k
        L[i:i] = ['// machines (perks, box, Pack-a-Punch) are the last ones of that list and stay', 'bw_lk_props()', '{', '    level endon("game_ended");',
                  '    while (!isdefined(%snm) || !isdefined(%sprops))' % (g, g), '    {', '        wait 1;', '    }', '    wait 4;', '    level.bw_lk_h = level.bw_lk_z;',
                  '    if (getdvar("bw_look_props", "") == "1")', '    {', '        return;', '    }',
                  '    for (level.bw_lk_j = level.bw_lk_z; level.bw_lk_j < %sprops.size - %snm; level.bw_lk_j++)' % (g, g), '    {',
                  '        level.bw_lk_q = %sprops[level.bw_lk_j];' % g, '        if (!isdefined(level.bw_lk_q))', '        {', '            continue;', '        }',
                  '        foreach (bw_lk_e2 in level.bw_lk_m)', '        {', '            if (isdefined(bw_lk_e2) && distance2d(bw_lk_e2.origin, level.bw_lk_q.origin) < bw_lk_e2.bw_lk_f - %d)' % show,
                  '            {', '                level.bw_lk_q hide();', '                level.bw_lk_h++;', '                break;', '            }', '        }', '    }',
                  '    setdvar("bw_look_st", getdvar("bw_look_st", "") + " stand-ins hidden " + level.bw_lk_h);', '}', '']
        L[L.index('    bw_lk_rows();')] += '\n    level thread bw_lk_props();'
    L += ['    bw_lk_add("%s", (%s, %s, %s), "%s", %d);' % (n, *(num(v) for v in at), d, round(far + show)) for n, at, d, far in place]
    return '\n'.join(L + ['}', ''])


def main(a=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('how', choices=('own', 'real'))
    ap.add_argument('project')
    ap.add_argument('--out', default=r'E:\zm_bo7_custom_ff')
    ap.add_argument('--theme', default='station', choices=list(THEMES))
    for p in PARTS:
        ap.add_argument('--' + p, help='own picture for the ' + p)
    ap.add_argument('--sky', nargs='*', default=[], help='room ids without a ceiling')
    ap.add_argument('--glb')
    ap.add_argument('--levels', type=int, nargs='*')
    ap.add_argument('--pieces', type=int, default=1, help='real: cut a big level into at most so many zones')
    ap.add_argument('--tex', type=int, default=512, help='real: largest side of a picture')
    ap.add_argument('--hd', type=int, default=0, help='real: also a sharper version with pictures up to this size (switch in the F7 menu)')
    ap.add_argument('--detail', type=int, default=2, help='real: props get simpler, inches')
    ap.add_argument('--folder')
    ap.add_argument('--plan', action='store_true', help='real: only check, build nothing')
    o = ap.parse_args(a)
    with open(o.project, encoding='utf-8') as f:
        proj = json.load(f)
    if proj.get('yaw'):
        ap.error('this map is turned (yaw %s): not supported yet' % proj['yaw'])
    if o.how == 'own':
        mods, place = own_look(proj, o.out, o.theme, {p: getattr(o, p) for p in PARTS}, o.sky)
    else:
        if not o.glb:
            ap.error('real needs --glb')
        mods, place, _rep = real_look(proj, o.glb, o.out, o.levels, cap=o.tex, detail=o.detail, most=min(o.pieces, 26), folder=o.folder, plan_only=o.plan, hd=o.hd)
        if o.plan:
            return 0
    if not mods:
        print('nothing was built')
        return 1
    d = os.path.join(mods[0], 'scripts')
    os.makedirs(d, exist_ok=True)
    g = os.path.join(d, 'zm_blackwing_look_%s.gsc' % proj['map'])
    with open(g, 'w', encoding='utf-8', newline='\n') as f:
        f.write(script(proj, place, original=o.how == 'real'))
    print('\n'.join(mods + [g]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
