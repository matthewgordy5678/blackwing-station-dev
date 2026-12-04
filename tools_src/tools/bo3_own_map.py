r"""bo3_own_map.py (12-04): one tool that makes an ORIGINAL BO3 map its OWN map in BO7: a clean stage with nothing of a BO7 map to be seen, the BO3 shapes,
pictures, light and sky, solid floors, BO3's own doors with their prices, perks, box places, Pack-a-Punch, wall guns, zombies with paths, card and loading screen.

  py -3.12 tools\bo3_own_map.py list                         the maps and how far each one is
  py -3.12 tools\bo3_own_map.py zm_prototype                 all steps, finished ones are not done again
  py -3.12 tools\bo3_own_map.py zm_prototype --step solid    only one step: read, solid, look, sky, pictures, script, mod
  py -3.12 tools\bo3_own_map.py zm_prototype --again solid   this step and all after it again

OFFLINE: everything happens on this PC, out of the owner's own BO3. ONLINE: own_map_share.py gives friends the small recipe (no game files); they build the same
map out of their own BO3 and the tool checks that both have the same.
Honest limits: BO7 (Kronos) can not load a new level file, so the map stands on its own stage high over a small BO7 map that is hidden. Zombies, machines and guns
are BO7's where the original is not built yet. Only reads BO3 and BO7, writes only into --out and the staging folder. Never starts a game, never installs."""
import argparse, collections, json, os, re, shutil, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np
import bo3_solid_map as S
import bo3_whole_map_to_ff as W
OUT, GW = r'E:\zm_bo7_custom_ff', r'E:\zm_bo7_propmatch\gw'
MODS = r'D:\zm_bo7_staging\mods'
OLD = {'zm_battlefront_outbreak': 'bo3_blackwing_map', 'zm_theater': 'bo3_kino_map', 'zm_zod': 'bo3_zod_map'}
NAMES = {'zm_prototype': ('Nacht der Untoten', 'WaW'), 'zm_asylum': ('Verruckt', 'WaW'), 'zm_sumpf': ('Shi No Numa', 'WaW'), 'zm_factory': ('The Giant', 'BO3'),
         'zm_theater': ('Kino der Toten', 'BO1'), 'zm_cosmodrome': ('Ascension', 'BO1'), 'zm_temple': ('Shangri-La', 'BO1'), 'zm_moon': ('Moon', 'BO1'),
         'zm_tomb': ('Origins', 'BO2'), 'zm_zod': ('Shadows of Evil', 'BO3'), 'zm_castle': ('Der Eisendrache', 'BO3'), 'zm_island': ('Zetsubou No Shima', 'BO3'),
         'zm_stalingrad': ('Gorod Krovi', 'BO3'), 'zm_genesis': ('Revelations', 'BO3'), 'zm_harvest_feast': ('Harvest Feast', 'Blackwing'), 'zm_battlefront_mustafar': ('Mustafar', 'Blackwing'),
         'zm_battlefront_outbreak': ('Blackwing Station', 'Blackwing')}
HOST = 'zm_sat_firefly'
STEPS = ('read', 'solid', 'look', 'things', 'sky', 'pictures', 'script', 'mod')
PERKS = {'specialty_quickrevive': ('Quick Revive', 500), 'specialty_armorvest': ('Juggernog', 2500), 'specialty_fastreload': ('Speed Cola', 3000),
         'specialty_doubletap2': ('Double Tap', 2000), 'specialty_staminup': ('Stamin-Up', 2000), 'specialty_additionalprimaryweapon': ('Mule Kick', 4000),
         'specialty_deadshot': ('Deadshot', 1500), 'specialty_widowswine': ('Widows Wine', 4000), 'specialty_electriccherry': ('Electric Cherry', 2000),
         'specialty_phdflopper': ('PhD Flopper', 2000)}


VERSION = '1'
GLOW = .008                                                                  # 1 = far too bright; see custom_ff_core.glow_strength
BUILD = ('zones', 'tris', 'reach', 'gain', 'sky', 'glow')                           # what a friend needs to get the same map


def say(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def glb_of(name, gw=GW):
    for d in (OLD.get(name), 'bo3_map_' + name):
        p = os.path.join(gw, d, 'bo3', 'maps', name + '.glb') if d else ''
        if os.path.isfile(p):
            return p


def vec(s):
    return [float(v) for v in s.split()]


def read(name, ents):
    """what the BO3 map itself says about its places -> recipe (BO3 units)"""
    by = collections.defaultdict(list)
    for e in ents:
        by[e.get('targetname', '')].append(e)
    title, game = NAMES.get(name, (name, 'BO3'))
    sp = [e for e in ents if e.get('targetname') == 'initial_spawn_points' or e.get('script_noteworthy') == 'initial_spawn' or e.get('classname') == 'info_player_start']
    sp = [e for e in sp if 'origin' in e]
    if not sp:
        raise SystemExit('%s: the map has no player start' % name)
    r = {'format': 'blackwing_own_map/1', 'map': name, 'title': title, 'game': game, 'host': HOST, 'start': vec(sp[0]['origin']), 'starts': [vec(e['origin']) for e in sp[:8]], 'start_yaw': vec(sp[0].get('angles', '0 0 0'))[1],
         'doors': [], 'props': [], 'models': [], 'power': None, 'sky': None}
    doors = {}
    for e in ents:
        t = e.get('targetname', '')
        if t not in ('zombie_door', 'zombie_debris', 'zombie_airlock_buy') or 'origin' not in e:
            continue
        g = e.get('target', '') or '%s_%s' % (t, e['origin'])
        p, parts = vec(e['origin']), by.get(e.get('target', '-'), [])
        at = [vec(q['origin']) for q in parts if q.get('classname') == 'script_brushmodel' and 'origin' in q] or [vec(q['origin']) for q in parts if 'origin' in q]
        at = min(at, key=lambda q: np.linalg.norm(np.subtract(q, p)), default=p)
        if np.linalg.norm(np.subtract(at, p)[:2]) > 170:
            at = p
        d = doors.setdefault(g, {'id': g, 'cost': int(float(e.get('zombie_cost') or 0)), 'kind': 'debris' if 'debris' in t else 'door', 'electric': e.get('script_noteworthy') == 'electric_door',
                                 'flag': e.get('script_flag', ''), 'at': [], 'brushes': [], 'models': []})
        if all(np.linalg.norm(np.subtract(at, q)) > 100 for q in d['at']):
            d['at'].append([round(v, 1) for v in at])
        for q in parts:
            m = q.get('model', '')
            if m.startswith('*') and m not in d['brushes']:
                d['brushes'].append(m)
            elif q.get('classname') == 'script_model' and m and 'origin' in q:
                o = {'model': m, 'pos': vec(q['origin']), 'angles': vec(q.get('angles', '0 0 0'))}
                if o not in d['models']:
                    d['models'].append(o)
    r['doors'] = [d for d in doors.values()]
    seen = set()

    def prop(kind, e, **kw):
        k = (kind, e['origin'])
        if k not in seen:
            seen.add(k)
            r['props'].append({'kind': kind, 'pos': [round(v, 1) for v in vec(e['origin'])], 'yaw': vec(e.get('angles', '0 0 0'))[1] % 360, **kw})
    for e in ents:
        t, c = e.get('targetname', ''), e.get('classname', '')
        if 'origin' not in e:
            continue
        if t == 'zm_perk_machine' and e.get('script_noteworthy') in PERKS:
            n, cost = PERKS[e['script_noteworthy']]
            prop('perk', e, what=n, bo3=e['script_noteworthy'], cost=cost, model=e.get('model', ''))
        elif t == 'weapon_upgrade' and e.get('zombie_weapon_upgrade'):
            g = next((q for q in by.get(e.get('target', '-'), []) if q.get('model') and 'origin' in q), None)       # BO3 itself says which gun hangs where
            prop('wallbuy', e, what=e['zombie_weapon_upgrade'], **({'gun': g['model'], 'gun_at': vec(g['origin']), 'gun_angles': vec(g.get('angles', '0 0 0'))} if g else {}))
        elif t == 'treasure_chest_use':
            prop('box', e, name=e.get('script_noteworthy', ''))
        elif t == 'zm_pack_a_punch' or 'packapunch' in c:
            prop('pap', e)
        elif 'wallbarrier' in c or 'woodbarrier' in c or 'barrier' in c and 'window' in c:
            prop('window', e)
        elif t == 'bgb_machine_use':
            prop('gum', e)
        elif t == 'perk_random_machine':
            prop('wunderfizz', e)
        elif re.match(r'use_(elec|power|master)\w*switch', t) and not r['power']:
            r['power'] = {'pos': vec(e['origin']), 'yaw': 0}
    for e in ents:                                                            # the sky's name is in the world or in the sun volume
        for k, v in e.items():
            m = re.match(r'(skybox_\w+)', v) if 'sky' in k.lower() or 'model' in k.lower() else None
            if m and not r['sky']:
                r['sky'] = m[1]
    return r


def fence(fl, fu, lo, r):
    """the windows: zombies come through, players do not. A wall as wide as the opening"""
    n = np.array(fl.shape)
    for p in r['props']:
        if p['kind'] != 'window':
            continue
        a = np.radians(p['yaw'])
        for s in range(-80, 81, 8):
            for d in (-8, 8):
                x, y = p['pos'][0] - np.sin(a) * s + np.cos(a) * d, p['pos'][1] + np.cos(a) * s + np.sin(a) * d
                i, j = int((x - lo[0]) // S.CELL), int((y - lo[1]) // S.CELL)
                k0, k1 = int((p['pos'][2] - 40 - lo[2]) // S.VZ), int((p['pos'][2] + 130 - lo[2]) // S.VZ)
                if 0 <= i < n[0] and 0 <= j < n[1]:
                    fl[i, j, max(0, k0):k1] = False
                    fu[i, j, max(0, k0):k1] = True


class Solid:
    """floors that can be walked on, out of the shapes of the map"""
    def __init__(self, fl, fu, lo, r, log=say):
        self.lo, self.log = np.array(lo, float), log
        self.seen = None
        for p in r.get('starts') or [r['start']]:                             # BO3 drops the players from up to 100 units
            for dz in (0, -32, -64, -96, -128, 32):
                try:
                    s, self.free = S.walk(fl, fu, lo, [p[0], p[1], p[2] + dz])
                except SystemExit:
                    continue
                if self.seen is None or len(s) > 2 * len(self.seen):
                    self.seen = s
                    r['start'] = p
                break
        if self.seen is None:
            raise SystemExit('no floor under any player start')
        self.main = set(self.seen)
        log('floor cells from the start:', len(self.main))
        self.col = collections.defaultdict(list)
        self._index(self.main)
        for p in r['props']:                                                  # rooms that only a teleporter reaches (Pack-a-Punch): an island of their own
            if p['kind'] not in ('pap', 'perk', 'box', 'gum') or self.floor(*p['pos']):
                continue
            try:
                s, _f = S.walk(fl, fu, lo, [p['pos'][0], p['pos'][1], p['pos'][2] + 2])
            except SystemExit:
                s = self._beside(fl, fu, lo, p)
            if s and 12 < len(s) < 6000:
                log('an island at', p['kind'], p['pos'], len(s), 'cells')
                self._index(s - self.seen); self.seen |= s

    def _beside(self, fl, fu, lo, p):
        for d in (48, 80):
            for a in range(0, 360, 45):
                try:
                    return S.walk(fl, fu, lo, [p['pos'][0] + d * np.cos(np.radians(a)), p['pos'][1] + d * np.sin(np.radians(a)), p['pos'][2] + 2])[0]
                except (SystemExit, IndexError):
                    pass

    def _index(self, cells):
        for a, b, z in cells:
            self.col[a, b].append(z)

    def cell(self, x, y):
        return int((x - self.lo[0]) // S.CELL), int((y - self.lo[1]) // S.CELL)

    def z(self, k):
        return self.lo[2] + (k + .5) * S.VZ

    def floor(self, x, y, z, reach=3, up=90):
        a, b = self.cell(x, y)
        best = None
        for i in range(a - reach, a + reach + 1):
            for j in range(b - reach, b + reach + 1):
                for k in self.col.get((i, j), ()):
                    h = self.z(k) - z
                    if abs(h) < up:
                        d = (i - a) ** 2 + (j - b) ** 2 + abs(h) / 16
                        if best is None or d < best[0]:
                            best = (d, self.z(k), (i, j, k))
        return best and best[1]

    def free_yaw(self, x, y, z):
        """the side with the most floor = where the front looks"""
        s = []
        for yaw in (0, 90, 180, 270):
            dx, dy = round(np.cos(np.radians(yaw))), round(np.sin(np.radians(yaw)))
            n = 0
            for d in range(24, 170, 16):
                for e in (-24, 0, 24):
                    c = self.cell(x + dx * d - dy * e, y + dy * d + dx * e)
                    n += any(abs(self.z(k) - z) < 60 for k in self.col.get(c, ()))
            s.append((n, yaw))
        return max(s)[1]

    def opening(self, x, y, z):
        """how wide the way is at a door -> (along 'x' or 'y', middle x, y, width, floor z)"""
        best = None
        for al in 'xy':
            for side in (0, 16, -16, 32, -32, 48, -48):
                px, py = (x, y + side) if al == 'x' else (x + side, y)
                a, b = self.cell(px, py)
                has = lambda t: any(abs(self.z(k) - z) < 110 for k in self.col.get((a + t, b) if al == 'x' else (a, b + t), ()))
                t0 = next((t for t in (0, 1, -1, 2, -2, 3, -3) if has(t)), None)
                if t0 is None:
                    continue
                l = h = t0
                while has(l - 1) and h - l < 30:
                    l -= 1
                while has(h + 1) and h - l < 30:
                    h += 1
                w = (h - l + 1) * S.CELL
                m = (self.lo[0] + (a + (l + h + 1) / 2) * S.CELL, py) if al == 'x' else (px, self.lo[1] + (b + (l + h + 1) / 2) * S.CELL)
                c = (w + abs(side) * 1.5, al, *m, w)
                if best is None or c[0] < best[0]:
                    best = c
        if best is None:
            return None
        _c, al, mx, my, w = best
        return {'along': al, 'pos': [round(float(mx), 1), round(float(my), 1)], 'width': int(w), 'z': self.floor(mx, my, z, up=130)}


def folder(o, *p):
    return os.path.join(o.out, '_own', o.map, *p)


def save(o, r):
    os.makedirs(folder(o), exist_ok=True)
    with open(folder(o, 'recipe.json'), 'w', encoding='utf-8') as f:
        json.dump(r, f, indent=1)


def load(o):
    with open(folder(o, 'recipe.json'), encoding='utf-8') as f:
        return json.load(f)


def sky_picture(name, want=None):
    im = os.path.join(os.path.dirname(os.path.dirname(glb_of(name))), 'images')
    sky = [n for n in (os.listdir(im) if os.path.isdir(im) else ()) if n.lower().startswith('skybox') and n.lower().endswith('.png')]
    want = os.path.basename(want or '').lower()
    sky.sort(key=lambda n: (-len(os.path.commonprefix([n.lower(), want])), -os.path.getsize(os.path.join(im, n))))
    return os.path.join(im, sky[0]) if sky else None


def step_read(o):
    if os.path.isfile(folder(o, 'recipe.json')) and o.again != 'read' and o.step != 'read':
        r = load(o)                                                           # made before, or it came from a friend: the same choices as there
        for k, v in (r.get('build') or {}).items():
            if k in BUILD:
                setattr(o, k, v)
        if r.get('sky') and not os.path.isfile(r['sky'].get('picture') or ''):
            r['sky']['picture'] = sky_picture(o.map, r['sky'].get('picture') or r['sky'].get('name'))
            save(o, r)
        return
    glb = glb_of(o.map)
    if not glb:
        raise SystemExit('%s is not exported yet: py -3.12 tools\\bo3_all_maps.py export %s' % (o.map, o.map))
    ents = W.entities(os.path.splitext(glb)[0] + '.map_ents')
    r = read(o.map, ents)
    pts = W.used_points(ents)
    s = np.array(r['start'])
    near = pts[np.linalg.norm((pts - s)[:, :2], axis=1) < 9000]
    r['box'] = [round(float(v)) for v in (*(near.min(0) - (700, 700, 350)), *(near.max(0) + (700, 700, 700)))]
    sky = sky_picture(o.map, r['sky'])
    r['sky'] = {'name': r['sky'], 'picture': sky}
    r['build'] = {k: getattr(o, k) for k in BUILD}
    save(o, r)
    say('%s: %d doors, %s, power switch %s, sky %s' % (r['title'], len(r['doors']), dict(collections.Counter(p['kind'] for p in r['props'])), bool(r['power']), sky and os.path.basename(sky)))


def moving(r):
    """the brushes of the doors: BO3 takes them away, so they are no part of the standing map"""
    return tuple('brushmodel_%s/' % b[1:] for d in r['doors'] for b in d['brushes'])


def grid(o, r):
    p = folder(o, 'grid.npz')
    if os.path.isfile(p):
        z = np.load(p)
        if list(z['box']) == r['box']:
            return z['fl'], z['fu']
    import bo3_map_room_to_ff as R
    fl, fu = S.grids(R.Map(glb_of(o.map)), r['box'][:3], r['box'][3:], skip=S.SKIP + moving(r), log=say)
    np.savez_compressed(p, fl=fl, fu=fu, box=r['box'])
    return fl, fu


def parts(links):
    lab, out = {}, []
    for i in range(len(links)):
        if i not in lab:
            q, l = [i], []
            lab[i] = len(out)
            while q:
                a = q.pop()
                l.append(a)
                for b in links[a]:
                    if b not in lab:
                        lab[b] = len(out)
                        q.append(b)
            out.append(l)
    return out


def join(P, L, far=150, high=100):
    """BO3 lets players and zombies jump off an edge: floors next to each other with a step between them belong together"""
    P, n = np.array(P, float), 0
    while True:
        g = parts(L)
        if len(g) < 2:
            return n
        lab = np.zeros(len(P), int)
        for i, l in enumerate(g):
            lab[l] = i
        best = None
        for l in sorted(g, key=len)[:-1]:
            d = np.linalg.norm(P[l][:, None, :2] - P[None, :, :2], axis=2)
            h = np.abs(P[l][:, None, 2] - P[None, :, 2])
            d = np.where((lab[None, :] == lab[l[0]]) | (d > far) | (h > high), 1e9, d + h)
            k = np.unravel_index(np.argmin(d), d.shape)
            if d[k] < 1e8 and (best is None or d[k] < best[0]):
                best = (d[k], l[k[0]], int(k[1]))
        if best is None:
            return n
        _d, a, b = best
        L[a].append(b); L[b].append(a)
        n += 1


def step_solid(o):
    r = load(o)
    fl, fu = grid(o, r)
    fence(fl, fu, r['box'][:3], r)
    s = Solid(fl, fu, r['box'][:3], r)
    marks = [('start', *r['start'][:2])]
    for d in r['doors']:
        d['openings'] = [q for q in (s.opening(*p) for p in d['at']) if q]
        marks += [('%s %d' % (d['id'], d['cost']), *q['pos']) for q in d['openings']]
    for p in r['props']:
        z = s.floor(*p['pos'], reach=4, up=130)
        p['floor'] = None if z is None else round(float(z), 1)
        if z is not None:
            p['front'] = s.free_yaw(p['pos'][0], p['pos'][1], z)
        marks.append((p.get('what') or p['kind'], *p['pos'][:2]))
    if r['power']:
        z = s.floor(*r['power']['pos'], reach=4, up=130)
        r['power'].update(floor=None if z is None else float(z), front=s.free_yaw(*r['power']['pos'][:2], z or 0))
        marks.append(('power', *r['power']['pos'][:2]))
    s.seen = S.top(s.seen)
    S.picture(s.seen, s.free, r['box'][:3], folder(o, 'floor.png'), marks)
    z0 = s.floor(*r['start'], up=200)
    r['start_floor'] = float(z0)
    off = [p.get('what') or p['kind'] for p in r['props'] if p['floor'] is None]
    say('without a floor beside them:', off or 'none', '| doors without an opening:', [d['id'] for d in r['doors'] if not d['openings']] or 'none')
    if not o.look_only:
        p = S.plan(s.seen, r['box'][:3], log=say)
        say('ways down between floors that are not joined:', join(p['points'], p['links']), '| parts now', sorted(map(len, parts(p['links'])), reverse=True)[:6])
        p['guard'] = [[int(k[0]), int(k[1]), v] for k, v in S.guard(s.seen).items()]            # every floor of the map: the script holds a player there even where a solid piece is missing
        p['guard_box'] = [float(v) for v in r['box'][:3]]
        with open(folder(o, 'solid.json'), 'w') as f:
            json.dump(p, f)
    c = np.array(sorted(s.seen), float)
    r['floor_box'] = [round(float(v)) for v in (*(np.array(r['box'][:3]) + c.min(0) * (32, 32, 8)), *(np.array(r['box'][:3]) + (c.max(0) + 1) * (32, 32, 8)))]
    r['cells'] = len(c)
    save(o, r)
    say('floor cells', len(c), 'box', r['floor_box'])


def pieces(o, r):
    """any size of map: the rooms as fine as the zones allow, the country around them coarse"""
    import bo3_map_room_to_ff as R
    f, mp, skip = r['floor_box'], R.Map(glb_of(o.map)), moving(r)
    a, b = np.array(f[:3]) - (260, 260, 220), np.array(f[3:]) + (260, 260, 620)
    A, B = np.floor(a / W.CELL).astype(int), np.ceil(b / W.CELL).astype(int)
    out, rest = [], None
    for d in W.DETAILS[1:]:
        c, n = W.triangles(mp, skip, d)
        i = ((c >= A) & (c < B)).all(1)
        say('detail %d inch: %d triangles in and beside the rooms, %d around' % (d, n[i].sum(), n[~i].sum()))
        if n[i].sum() <= o.zones * o.tris * 1.3:
            break
    parts = W.split(c[i], n[i], max(o.tris * 1.4, n[i].sum() / o.zones * 1.25), 8192)
    for cc, nn in parts:
        q = cc.min(0), cc.max(0) + 1
        out.append({'box': [int(v) for v in (*(q[0] * W.CELL), *(q[1] * W.CELL))], 'tris': min(o.tris, int(nn.sum() * 1.02)), 'detail': int(d), 'in_map': int(nn.sum()), 'ring': 0})
    c, n = c[~i], n[~i]                                                       # four sides and what is over and under, up to --reach
    k = ((c >= A - int(o.reach // W.CELL)) & (c < B + int(o.reach // W.CELL))).all(1)
    c, n = c[k], n[k]
    for m in (c[:, 0] < A[0], (c[:, 0] >= B[0]), (c[:, 0] >= A[0]) & (c[:, 0] < B[0]) & (c[:, 1] < A[1]), (c[:, 0] >= A[0]) & (c[:, 0] < B[0]) & (c[:, 1] >= B[1])):
        if n[m].sum() > 300:
            q = c[m].min(0), c[m].max(0) + 1
            out.append({'box': [int(v) for v in (*(q[0] * W.CELL), *(q[1] * W.CELL))], 'tris': int(min(o.tris * .45, n[m].sum())), 'detail': 8, 'in_map': int(n[m].sum()), 'ring': 1})
    return out


def center(r):
    """the place of the map that stands on the stage's middle: BO3 units"""
    f = r['floor_box']
    return np.array([round((f[0] + f[3]) / 2), round((f[1] + f[4]) / 2), round(r['start_floor'])], float)


def shine(o):
    import custom_ff_core as C
    C.MATERIAL_PATCH = C.glow_strength(o.glow)


def light_level(o, r):
    """maps are made for very different lamps (Nacht 0.05, our Harvest 9): one strength for the whole map, so that the bright fifth of the rooms is as bright as on the photos of BO3"""
    got, f = [], np.array(r['floor_box'], float)
    for p in r['pieces']:
        k = os.path.join(o.out, '_light', p['folder'] + '.npz')
        if os.path.isfile(k) and not p['ring']:
            with np.load(k) as z:
                at, e = z['at'], z['e']
            e = e[((at > f[:3] - 200) & (at < f[3:] + (200, 200, 400))).all(1)]
            got.append((e[:, :3] + e[:, 3:] * o.sky).max(1))
    p80 = float(np.percentile(np.concatenate(got), 80)) if got and sum(map(len, got)) else 0
    return round(min(4.0, .9 / max(p80, 1e-3)), 3), p80


def one_piece(o, r, i, p, only=False):
    """one part of the map -> its zone (several of these run side by side)"""
    import bo3_map_room_to_ff as R
    shine(o)
    fo, glb, sky = p['folder'], glb_of(o.map), r['sky']['picture']
    lo, hi = np.array(p['box'][:3], float), np.array(p['box'][3:], float)
    at = np.round((lo + hi) / 2)
    at[2] = center(r)[2]
    bake = {'rays': 32 if not p['ring'] else 16, 'sky': (sky, 1.0) if sky else (.55, .62, .75), 'size': 96 if not p['ring'] else 220, 'colors': 28 if not p['ring'] else 14,
            'most': 5 if not p['ring'] else 2, 'gain': o.gain, 'sky_gain': o.sky, 'pixels': 230e6 if not p['ring'] else 90e6, 'only': only}
    tell = lambda *a: say('[%d]' % (i + 1), *a)
    tell('piece', i + 1, 'of', len(r['pieces']), p)
    R.build(glb, fo, lo, hi, at, o.out, p['tris'], 260 if not p['ring'] else 150, 512 if not p['ring'] else 256, skip=moving(r), shown='%s %d' % (r['title'], i + 1),
            maps=(r['host'],), detail=p['detail'], baked=bake, log=tell)
    if only:
        return fo
    with open(os.path.join(o.out, fo, 'bw_models.json'), encoding='utf-8') as f:
        m = [(q['name'], (at - center(r)).tolist(), q.get('radius', 1500)) for q in json.load(f)['models']]
    with open(os.path.join(o.out, fo, 'place.json'), 'w') as f:
        json.dump(m, f)
    shutil.rmtree(os.path.join(o.out, '_work_' + fo), ignore_errors=True)
    return fo


def side_by_side(o):
    """how many pieces at once: what memory and processor give"""
    n = getattr(o, 'jobs', 0) or 0
    if n:
        return n
    import ctypes
    b = ctypes.create_string_buffer(64)
    ctypes.c_uint32.from_buffer(b).value = 64
    free = ctypes.c_uint64.from_buffer(b, 16).value / 2 ** 30 if os.name == 'nt' and ctypes.windll.kernel32.GlobalMemoryStatusEx(b) else 8
    return max(1, min(4, int(free // 3), (os.cpu_count() or 4) // 4))


def step_look(o):
    r = load(o)
    if not r.get('pieces') or o.again == 'look':
        r['pieces'] = pieces(o, r)
        save(o, r)
    rows = sorted(r['pieces'], key=lambda p: bool(p['ring']))
    for i, p in enumerate(rows):
        p['folder'] = '%s_%02d' % (zone(o.map), i)
    r['zones'] = [p['folder'] for p in rows]
    save(o, r)
    todo = [(i, p) for i, p in enumerate(rows) if getattr(o, 'relight', False) or not os.path.isfile(os.path.join(o.out, p['folder'], 'place.json'))]
    if not o.gain:                                                            # 0 = measured: first the light of all pieces (kept), then one strength for all
        dark = [(i, p) for i, p in enumerate(rows) if not p['ring'] and not os.path.isfile(os.path.join(o.out, '_light', p['folder'] + '.npz'))]
        say('light first:', len(dark), 'pieces')
        many(o, r, dark, True)
        o.gain, p80 = light_level(o, r)
        say('the bright fifth of the rooms has light %.3f, strength %.3f' % (p80, o.gain))
    r.setdefault('build', {}).update(gain=o.gain, sky=o.sky, glow=o.glow)
    save(o, r)
    many(o, r, todo)


def many(o, r, todo, only=False):
    from concurrent.futures import ProcessPoolExecutor
    n = min(side_by_side(o), len(todo))
    say(len(todo), 'pieces to make,', n, 'at once')
    if n < 2:
        for i, p in todo:
            one_piece(o, r, i, p, only)
        return
    with ProcessPoolExecutor(n) as ex:
        jobs = [ex.submit(one_piece, o, r, i, p, only) for i, p in todo]
        bad = [str(j.exception())[-300:] for j in jobs if j.exception()]
    if bad:
        raise SystemExit('%d pieces failed: %s' % (len(bad), bad[0]))


def zone(m):
    return 'bw_own_' + re.sub('^zm_', '', m)


def step_things(o):
    import bo3_own_map_things as T
    shine(o)
    r = load(o)
    o.gain = o.gain or (r.get('build') or {}).get('gain') or light_level(o, r)[0]
    sky = r['sky']['picture']
    fo = zone(o.map) + '_things'
    r['things'] = T.make(glb_of(o.map), r, fo, o.out, o.gain, o.sky, (sky, 1.0) if sky else (.55, .62, .75), log=say)
    r['things_folder'] = fo if r['things'] else None
    save(o, r)


def step_sky(o):
    import bo3_sky_dome as D
    shine(o)
    r = load(o)
    fo = zone(o.map) + '_sky'
    f = r['floor_box']
    rad = max(6000.0, np.hypot(f[3] - f[0], f[4] - f[1]) / 2 + o.reach * 1.5 + 400)
    if r['sky']['picture'] and (getattr(o, 'relight', False) or not os.path.isfile(os.path.join(o.out, fo, 'bw_models.json'))):
        D.build(r['sky']['picture'], fo, o.out, rad, 1.0, shown=r['title'] + ' sky', maps=(r['host'],), log=say)
        shutil.rmtree(os.path.join(o.out, '_work_' + fo), ignore_errors=True)
    r['sky'].update(folder=fo, radius=float(rad))
    save(o, r)


def step_pictures(o):
    r = load(o)
    import own_map_pictures as Q
    r['pictures'] = Q.make(r, folder(o, 'images'))
    save(o, r)


def looks_of(o, r, far=4200):
    """[(model, where on the stage, from how far it is drawn; 0 = always)]"""
    out, f = [], r['floor_box']
    big = max(f[3] - f[0], f[4] - f[1]) > 1.4 * far                            # a small map is drawn as a whole
    for p in r.get('pieces') or []:
        q = os.path.join(o.out, p.get('folder', '-'), 'place.json')
        if os.path.isfile(q):
            with open(q) as g:
                out += [(n, at, int(far + rad) if big and not p['ring'] else 0) for n, at, rad in json.load(g)]
    s = r['sky'].get('folder')
    if s and os.path.isfile(os.path.join(o.out, s, 'bw_models.json')):
        out.append((s + '_01', [0, 0, 0], 0))
    return out


def step_script(o):
    import bo3_own_map_script as X
    r = load(o)
    with open(folder(o, 'solid.json')) as f:
        plan = json.load(f)
    if not r.get('extras') and glb_of(o.map):                                 # traps, dogs, teleporter, song pieces, outside of the windows
        import bo3_own_map_extras as E
        r['extras'] = E.read(W.entities(os.path.splitext(glb_of(o.map))[0] + '.map_ents'))
    import own_map_mini as M
    os.makedirs(folder(o, 'images'), exist_ok=True)
    r['mini'] = M.make(r, plan, os.path.join(folder(o, 'images'), 'bw_own_%s_mini.png' % o.map))
    L = looks_of(o, r)
    r['zones'] = sorted({n.rsplit('_', 1)[0] for n, _a, _s in L} | ({r['things_folder']} if r.get('things_folder') else set()))
    r['detail'] = {'models': len(L), 'floor_pieces': len(plan['floors']), 'wall_pieces': len(plan['walls']), 'way_points': len(plan['points'])}
    with open(folder(o, 'data.gsc'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(X.data(0, r, plan, L, center(r)))
    save(o, r)
    say('script data', r['detail'], 'zones', r['zones'])


def step_mod(o):
    """one mod for all own maps that are ready: scripts, loading screens, pictures"""
    import bo3_own_map_script as X
    mod = os.path.join(o.mods, 'blackwing_own_maps')
    ready = []
    for m in sorted(os.listdir(os.path.join(o.out, '_own'))):
        p = os.path.join(o.out, '_own', m)
        if os.path.isfile(os.path.join(p, 'data.gsc')):
            with open(os.path.join(p, 'recipe.json'), encoding='utf-8') as f:
                r = json.load(f)
            if r.get('detail', {}).get('models'):
                ready.append((m, p, r))
    if not ready:
        raise SystemExit('no map is ready')
    maps = []
    for i, (m, p, _r) in enumerate(ready):
        with open(os.path.join(p, 'data.gsc'), encoding='utf-8') as f:
            maps.append((m, f.read().replace('bw_m0_', 'bw_m%d_' % i)))
    for d in ('scripts', 'lua', 'images'):
        os.makedirs(os.path.join(mod, d), exist_ok=True)
    s = os.path.join(mod, 'scripts', 'zm_blackwing_own_maps.gsc')
    with open(s, 'w', encoding='utf-8', newline='\n') as f:
        f.write(X.engine(maps))
    with open(os.path.join(mod, 'mod.json'), 'w', encoding='utf-8') as f:
        json.dump({'name': 'Blackwing own maps', 'author': 'Blackwing', 'version': '1', 'type': 'ui', 'requires': ['stock_mod_zones'],
                   'description': 'Original BO3 maps, made out of your own BO3, each on a stage of its own: ' + ', '.join(r['title'] for _m, _p, r in ready) + '. Offline and private matches.'}, f, indent=4)
    pics = []
    for m, p, _r in ready:
        im = os.path.join(p, 'images')
        for n in (os.listdir(im) if os.path.isdir(im) else ()):
            if n.endswith('.png') and n.startswith('bw_own_'):
                shutil.copy2(os.path.join(im, n), os.path.join(mod, 'images', n))
                pics.append(m)
    q = os.path.join(HERE, 'own_map_loading_template.lua')
    if os.path.isfile(q):
        with open(q, encoding='utf-8') as f:
            t = f.read()
        with open(os.path.join(mod, 'lua', 'blackwing_own_maps_post.lua'), 'w', encoding='utf-8', newline='\n') as f:
            f.write(t.replace('--MAPS', ', '.join('["%s"] = true' % m for m in sorted(set(pics)))))
    import own_map_mini as M
    with open(os.path.join(HERE, 'own_map_minimap_template.lua'), encoding='utf-8') as f:
        t = f.read()
    with open(os.path.join(mod, 'lua', 'blackwing_own_minimap_post.lua'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(t.replace('--PACKS', '\n    '.join(M.lua_pack(m, r) for m, _p, r in ready if r.get('mini'))))
    for n in ('bw_mm_arrow.png', 'bw_mm_dot.png'):
        shutil.copy2(os.path.join(HERE, 'own_map', n), os.path.join(mod, 'images', n))
    say('mod', mod, 'maps', [m for m, _p, _r in ready], 'script', os.path.getsize(s))


def done(o, s):
    if s == 'read':
        return False
    r = load(o)
    has = lambda n: os.path.isfile(folder(o, n))
    if s == 'solid':
        return has('solid.json') and 'start_floor' in r
    if s == 'look':
        return bool(r.get('pieces')) and all(os.path.isfile(os.path.join(o.out, p.get('folder', '-'), 'place.json')) for p in r['pieces'])
    if s == 'things':
        return 'things' in r and (not r['things'] or os.path.isfile(os.path.join(o.out, r['things_folder'], 'mod.ff')))
    if s == 'sky':
        return not r['sky']['picture'] or os.path.isfile(os.path.join(o.out, r['sky'].get('folder') or '-', 'bw_models.json'))
    if s == 'pictures':
        return bool(r.get('pictures')) and os.path.isdir(folder(o, 'images'))
    return False


def run(o):
    """the one button: every step that is missing"""
    if not glb_of(o.map) and o.step in (None, 'read'):                         # any map of the owner's BO3, also one somebody made
        import bo3_all_maps as A
        say('copying', o.map, 'out of BO3')
        if A.export([o.map], o.out, 40):
            raise SystemExit('BO3 did not give the map ' + o.map)
    for s in ([o.step] if o.step else STEPS):
        again = o.again and STEPS.index(s) >= STEPS.index(o.again)
        if o.step or again or not done(o, s):
            t = time.time()
            say('=====', s)
            globals()['step_' + s](o)
            say('=====', s, 'ready in %d s' % (time.time() - t))


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('map'); a.add_argument('--out', default=OUT); a.add_argument('--mods', default=MODS); a.add_argument('--step', choices=STEPS); a.add_argument('--again', choices=STEPS)
    a.add_argument('--look-only', action='store_true')
    a.add_argument('--relight', action='store_true', help='same rooms, only another --gain / --sky / --glow (quick: the light rays are kept)')
    a.add_argument('--jobs', type=int, default=0, help='pieces made at the same time (0 = what the PC can take)')
    a.add_argument('--zones', type=int, default=4, help='zones for the rooms themselves'); a.add_argument('--tris', type=int, default=420000, help='triangles of one zone')
    a.add_argument('--reach', type=int, default=1500, help='how much country around the rooms'); a.add_argument('--gain', type=float, default=0, help='how strong the BO3 lamps are, 0 = measured for this map'); a.add_argument('--sky', type=float, default=12)
    a.add_argument('--glow', type=float, default=GLOW, help='how strong the light pictures shine in BO7')
    o = a.parse_args(argv)
    if o.map == 'list':
        for n_ in sorted(NAMES):
            o.map = n_
            f_ = folder(o)
            print('%-16s %-20s %s' % (n_, NAMES[n_][0], 'not exported' if not glb_of(n_) else ', '.join(s for s in ('recipe.json', 'solid.json', 'data.gsc') if os.path.isfile(os.path.join(f_, s))) or 'exported'))
        return
    if o.relight and not o.step:
        for o.step in ('look', 'things', 'sky', 'script', 'mod'):
            run(o)
        return
    run(o)


if __name__ == '__main__':
    main()
