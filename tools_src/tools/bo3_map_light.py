r"""bo3_map_light.py (12-04): how bright is every place of an ORIGINAL BO3 map? Uses the map's own lamps (GrayWolf puts them in the .glb) with real
shadows, the sky through the windows and two bounces. bo3_map_room_to_ff.py --baked puts the result into the BO7 models, so the rooms get the light
of BO3 and not the light of the BO7 map they stand on.

  py -3.12 tools\bo3_map_light.py <maps\zm_theater.glb> [--rays 48] [--sky r g b] --eye x y z --look x y z --show <png>

Needs embreex (py -3.12 -m pip install embreex --no-deps --target D:\zm_bo7_work\pylibs). Writes one picture: how the place looks in BO3. No game."""
import argparse, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
LIBS = r'D:\zm_bo7_work\pylibs'
if os.path.isdir(LIBS) and LIBS not in sys.path:
    sys.path.append(LIBS)
try:
    import numpy as np
except ImportError:
    raise SystemExit("bo3_map_light needs numpy: py -3.12 -m pip install numpy")
import bo3_map_room_to_ff as R


def see_through(mp, name):
    """glass, decals, smoke and the sky let light pass"""
    al = (mp.mats.get(name) or {}).get('alpha')
    return al == 'blend' or any(s in name for s in ('decal', 'glass', 'skybox', 'sky_', 'chalk', 'grime', 'glow', '_alpha'))


def triangles(mp, lo, hi, detail=0, log=print):
    """-> corners (n, 3, 3), colour of every triangle (n, 3), all that blocks light"""
    P, C, cache, col = [], [], {}, {}
    for nd in mp.j['nodes']:
        if 'mesh' not in nd:
            continue
        me, M = mp.j['meshes'][nd['mesh']], R.matrix(nd)
        prop = not nd.get('name', '').startswith(('world', 'terrain', 'brushmodel'))
        for q in me['primitives']:
            a = mp.j['accessors'][q['attributes']['POSITION']]
            c = np.array([[x, y, z] for x in (a['min'][0], a['max'][0]) for y in (a['min'][1], a['max'][1]) for z in (a['min'][2], a['max'][2])])
            c = c @ M[:3, :3].T + M[:3, 3]
            if (c.min(0) > hi).any() or (c.max(0) < lo).any():
                continue
            gm = mp.j['materials'][q['material']]
            n = gm['name']
            why = R.undrawn(mp.mats.get(n), n)
            if see_through(mp, n) or why == 'helper':                          # a shadow-only wall does block light, that is what BO3 has it for
                continue
            if (mp.mats.get(n) or {}).get('alpha') in ('cutout', 'auto'):
                if n not in cache:
                    cache[n] = R.holes(mp, mp.mats[n])[0]
                if cache[n] < 0.6:
                    continue
            _r = R.prim(mp, q, detail if prop else 0, M, cache, with_extras=True)   # UCE-1213: c0/u1/vt are carried, not dropped
            v, _n, _u, t = _r[0], _r[1], _r[2], _r[3]
            if not len(t):
                continue
            v = v.astype(float) @ M[:3, :3].T + M[:3, 3]
            P.append(v[t].astype(np.float32))
            if n not in col:
                col[n] = np.array([.2, .18, .16], np.float32) if why else albedo(mp, gm)
            C.append(np.repeat(col[n][None], len(t), 0))
    log('%d triangles block light' % sum(map(len, P)))
    return np.concatenate(P), np.concatenate(C)


def albedo(mp, gm):
    """middle colour of a material, linear"""
    from PIL import Image
    m = mp.mats.get(gm['name']) or {}
    p = mp.img((m.get('albedo') or {}).get('path') or '-')
    if not p and m.get('layers'):
        p = mp.img((m['layers'][0].get('albedo') or {}).get('path') or '-')
    if not p:
        return np.array([.2, .18, .16], np.float32)
    with Image.open(p) as im:
        a = np.asarray(im.convert('RGB').resize((8, 8)), np.float32) / 255
    return np.clip((a ** 2.2).mean((0, 1)), .02, .8).astype(np.float32)


def lamps(mp, lo, hi, off=()):
    """-> list of arrays: place, way, colour x strength, range, cos of the inner and outer angle (-1 = point light)"""
    L = mp.j['extensions']['KHR_lights_punctual']['lights']
    o = []
    for i, nd in enumerate(mp.j['nodes']):
        k = nd.get('extensions', {}).get('KHR_lights_punctual')
        if not k:
            continue
        l, M = L[k['light']], R.matrix(nd)
        p, r = M[:3, 3], float(l.get('range') or 300)
        if (p + r < lo).any() or (p - r > hi).any():
            continue
        s = l.get('spot')
        w = -M[:3, 2] / (np.linalg.norm(M[:3, 2]) + 1e-9)
        o.append(np.concatenate([p, w, np.array(l.get('color', [1, 1, 1])[:3]) * l.get('intensity', 1), [r, np.cos(s['innerConeAngle']) if s else -1, np.cos(s['outerConeAngle']) if s else -1]]))
    return np.array(o, float).reshape(-1, 12)


class Scene:
    def __init__(self, P):
        from embreex import rtcore_scene
        from embreex.mesh_construction import TriangleMesh
        self.s, self.P = rtcore_scene.EmbreeScene(), P
        TriangleMesh(self.s, P)

    def free(self, o, d, far):
        """True = nothing between o and o + d * far (d has length 1)"""
        r = self.s.run(o.astype(np.float32), d.astype(np.float32), dists=np.asarray(far, np.float32), query='OCCLUDED')
        return np.asarray(r) == -1

    def hit(self, o, d):
        r = self.s.run(o.astype(np.float32), d.astype(np.float32), query='INTERSECT', output=1)
        return np.asarray(r['primID']), np.asarray(r['tfar'])


def direct(sc, p, n, L, cap=4.0):
    """light of the lamps at points p with normals n (strength as BO3 writes it / distance^2, soft end at the range)"""
    out = np.zeros((len(p), 3), np.float32)
    # Reuse the three contiguous coordinate arrays across lamps. Avoid forming an N x 3 vector
    # and doing a short-axis reduction for every point, including the ones outside each light.
    if not len(L) or not len(p):
        return out
    x, y, z = np.ascontiguousarray(p.T, dtype=np.result_type(p, np.asarray(L)))
    r2 = np.empty_like(x)
    part = np.empty_like(x)
    for l in L:
        np.subtract(l[0], x, out=r2)
        np.square(r2, out=r2)
        for a, b in ((l[1], y), (l[2], z)):
            np.subtract(a, b, out=part)
            np.square(part, out=part)
            r2 += part
        i = np.flatnonzero(r2 < l[9] ** 2)
        if not len(i):
            continue
        r = np.sqrt(r2[i]) + 1e-6
        u = (l[:3] - p[i]) / r[:, None]
        c = (u * n[i]).sum(1)
        f = np.clip(c, 0, 1) * np.clip(1 - (r / l[9]) ** 4, 0, 1) ** 2 / np.maximum(r, 12) ** 2
        if l[11] > -1:
            k = u @ l[3:6]        # the export has its spots turned round (12-26, all 10 maps); lamps() keeps them so: putlights.py wants them
            f = f * np.clip((k - l[11]) / max(l[10] - l[11], 1e-4), 0, 1) ** 2 if l[10] > l[11] else f * (k > l[11])
        j = f * l[6:9].max() > 1e-4
        if not j.any():
            continue
        i, f, u, r = i[j], f[j], u[j], r[j]
        ok = sc.free(p[i] + n[i] * .6, u, r - 2.0)
        e = (f * ok)[:, None] * l[6:9]
        out[i] += np.minimum(e, cap * l[6:9] / l[6:9].max())
    return out


def near(x, c, part=50000):
    """Same squared distances and first-index tie break, without an N x colours x 3 temporary."""
    def nearest(q):
        if q.shape[1] != 3 or c.shape[1] != 3 or q.dtype.kind != 'f' or c.dtype.kind != 'f':
            return ((q[:, None] - c[None]) ** 2).sum(2).argmin(1)
        d = np.square(q[:, None, 0] - c[None, :, 0])
        for axis in (1, 2):
            d += np.square(q[:, None, axis] - c[None, :, axis])
        return d.argmin(1)
    return np.concatenate([nearest(x[i:i + part]) for i in range(0, len(x), part)])


def around(n, rng):
    """one random way out of every surface, more of them straight up (cosine)"""
    a = rng.standard_normal((len(n), 3))
    d = n + a / (np.linalg.norm(a, axis=1)[:, None] + 1e-9) * .999
    return d / (np.linalg.norm(d, axis=1)[:, None] + 1e-9)


def sky_of(sky):
    """one colour, or (round-the-world picture, strength): -> how bright the sky is in a direction"""
    if len(sky) == 3:
        c = np.array(sky, np.float32)
        return lambda d: np.repeat(c[None], len(d), 0)
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    with Image.open(sky[0]) as im:
        a = (np.asarray(im.convert('RGB').resize((256, 128), Image.BOX), np.float32) / 255) ** 2.2 * sky[1]

    def at(d):
        u = (-np.degrees(np.arctan2(d[:, 1], d[:, 0])) / 360 % 1 * 256).astype(int) % 256
        v = np.clip((.5 - np.arcsin(np.clip(d[:, 2], -1, 1)) / np.pi) * 128, 0, 63).astype(int)
        return a[v, u]
    return at


def lift(e, g=1.0, top=.9, floor=.02):
    """brighter shadows, the bright places stay (12-04, Kino live: corners were black). g = 1 changes nothing, .6 is a good value. The colour of the light stays"""
    if g == 1:
        return e
    m = e.max(1)[:, None]
    return e * np.maximum(((m + floor) / top).clip(max=1) ** (g - 1), 1) + floor * (m < floor) * (1 - m / floor)


def light_team(work):
    """how many processes may work out the light of a piece; work = places x rays. One, as before, unless the program that builds asks for more:
    BW_MAP_LIGHT_TEAM = 0 (as many as fit) or a number. bo3_own_map.py does. A caller without a main guard would be run again in every helper.
    Also one: the frozen program, little work, a small PC, less than 6 GB of free memory, BO7 open. The light is the same to the last bit"""
    try:
        n = int(os.environ.get('BW_MAP_LIGHT_TEAM', '1'))
    except ValueError:
        n = 1
    if n == 1 or n < 0 or getattr(sys, 'frozen', False) or work < 600000 or os.name != 'nt':
        return 1
    import ctypes
    b = ctypes.create_string_buffer(64)
    ctypes.c_uint32.from_buffer(b).value = 64
    free = ctypes.c_uint64.from_buffer(b, 16).value / 2 ** 30 if ctypes.windll.kernel32.GlobalMemoryStatusEx(b) else 0
    if free < 6 or game_open():
        return 1
    return min(n or SEATS, SEATS, max(1, (os.cpu_count() or 4) // 3))


SEATS = 6
SEAT_NAME = 'Local\\BlackwingLightSeat%d'                                    # helpers on this PC, all lanes and builds together
LOOK = 5                                                                       # seconds between two looks whether the game was opened


def game_open():
    """BO7 or its launcher is open. Cannot tell = yes"""
    try:
        import bw_batch_models
        return bw_batch_models.game_open()
    except Exception:
        return True


class Seats:
    """as many of the SEATS as are free now, never waiting. Windows gives back the seats of a process that was ended (mutex)"""

    def __init__(self, n, name=None):
        import ctypes
        self.k, self.v, self.held = ctypes.WinDLL('kernel32'), ctypes.c_void_p, []
        self.k.CreateMutexW.restype = self.v
        for i in range(SEATS):
            if len(self.held) >= n:
                break
            h = self.k.CreateMutexW(None, False, (name or SEAT_NAME) % i)
            if not h:
                continue
            if self.k.WaitForSingleObject(self.v(h), 0) in (0, 0x80):          # free, or left behind by an ended process
                self.held.append(h)
            else:
                self.k.CloseHandle(self.v(h))

    def __enter__(self):
        return len(self.held)

    def __exit__(self, *_a):
        while self.held:
            h = self.held.pop()
            self.k.ReleaseMutex(self.v(h))
            self.k.CloseHandle(self.v(h))


MATE = None                                                                    # in a process of the team: the Light it works with


def _mate(P, C, N, L, sky):
    global MATE
    if os.name == 'nt':                                                        # whatever the owner does goes first
        import ctypes
        k = ctypes.WinDLL('kernel32')
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), 0x4000)
    MATE = Light.__new__(Light)
    MATE.P, MATE.C, MATE.N, MATE.L, MATE.sky, MATE.sc = P, C, N, L, sky_of(sky), Scene(P)


def _mate_ray(a):
    return MATE.wait_free(*a)


class Light:
    """prepare once for a map, then ask .at(points, normals)"""

    def __init__(self, glb, lo, hi, rays=48, sky=(.55, .62, .75), gain=1.0, log=print, later=False):
        self.lo, self.hi, self.rays, self.sky, self.log = np.array(lo, float), np.array(hi, float), rays, sky_of(sky), log
        self.sky_from = sky
        self.glb, self.gain, self.rng = glb, gain, np.random.default_rng(115)
        if not later:
            self.prepare()

    def prepare(self):
        t0, log = time.time(), self.log
        mp = R.Map(self.glb)
        self.P, self.C = triangles(mp, self.lo - 600, self.hi + 600, 6, log)
        self.L = lamps(mp, self.lo, self.hi)
        self.L[:, 6:9] *= self.gain
        log('%d lamps, %.0f s' % (len(self.L), time.time() - t0))
        self.sc = Scene(self.P)
        e1, e2 = self.P[:, 1] - self.P[:, 0], self.P[:, 2] - self.P[:, 0]
        self.N = np.cross(e1, e2)
        self.A = np.linalg.norm(self.N, axis=1)
        self.N /= self.A[:, None] + 1e-9

    def first(self, p, n):
        """lamps only"""
        return direct(self.sc, p, n, self.L)

    def gather(self, p, n, depth):
        """light that comes from lit walls (first 3) and from the sky (last 3)"""
        out = np.zeros((len(p), 6), np.float32)
        k = self.rays if depth == 2 else 1
        team = light_team(len(p) * k) if depth == 2 else 1
        if team > 1:
            from concurrent.futures.process import BrokenProcessPool
            before = self.rng.bit_generator.state
            try:
                with Seats(team) as team:
                    if team > 1:
                        return self.gather_team(p, n, depth, k, team)
            except (BrokenProcessPool, OSError, MemoryError) as e:             # no more processes or memory to be had: the same light, only slower
                self.log('the light is worked out in one process (%s)' % str(e)[:120])
                self.rng.bit_generator.state = before
        for _ in range(k):
            for i, e in self.wait_free(*self.throw(p, n, depth)):
                out[i] += e
        return out / k

    def gather_team(self, p, n, depth, k, team):
        """Only this process draws random numbers, in the old order: a ray, then the rays that go on from where it hit. Everything else about a ray
        needs no other ray, so it is worked out beside the others and added in the old order. If the game is opened the helpers go and this process
        does the rest alone, as before"""
        from collections import deque
        from concurrent.futures import ProcessPoolExecutor
        out, left = np.zeros((len(p), 6), np.float32), deque()
        ex = ProcessPoolExecutor(team, initializer=_mate, initargs=(self.P, self.C, self.N, self.L, self.sky_from))
        seen, r = time.time(), 0

        def add(most):
            while len(left) > most:
                for i, e in left.popleft().result():
                    out[i] += e
        try:
            while r < k:
                if time.time() - seen > LOOK:
                    if game_open():
                        self.log('BO7 or its launcher was opened: the light goes on in one process')
                        break
                    seen = time.time()
                left.append(ex.submit(_mate_ray, self.throw(p, n, depth)))
                r += 1
                add(team + 1)
            add(0)
        finally:
            ex.shutdown(wait=True, cancel_futures=True)
        for _ in range(r, k):
            for i, e in self.wait_free(*self.throw(p, n, depth)):
                out[i] += e
        return out / k

    def throw(self, p, n, depth):
        """one ray out of every place, and all random numbers that belong to it: -> the arguments of wait_free()"""
        d = around(n, self.rng)
        t, far = self.sc.hit(p + n * .6, d)
        i = np.flatnonzero(t >= 0)
        q = m = more = None
        if len(i):
            q = p[i] + n[i] * .6 + d[i] * far[i][:, None]
            m = self.N[t[i]]
            m = np.where(((m * d[i]).sum(1) > 0)[:, None], -m, m)
            if depth > 1:
                more = self.throw(q, m, depth - 1)
        return d, t, i, q, m, more

    def wait_free(self, d, t, i, q, m, more):
        """the light one ray brings, without random numbers: -> [(places, light), ..] to add in this order"""
        s = np.flatnonzero((t < 0) & (d[:, 2] > -.02))
        got = [(s, np.hstack([np.zeros((len(s), 3), np.float32), self.sky(d[s])]))]
        if len(i):
            e = np.hstack([self.first(q, m), np.zeros((len(i), 3))])
            if more is not None:
                g = np.zeros((len(i), 6), np.float32)
                for j, x in self.wait_free(*more):
                    g[j] += x
                e = e + g / 1
            got.append((i, e * np.tile(self.C[t[i]], 2)))
        return got

    def palette(self, E, w, colors=32):
        """the colours of light that are used most: (colors, 3). E = light, w = how big each place is"""
        rng = np.random.default_rng(115)                                     # its own: with self.rng fresh light (rays drawn from it) and kept light gave different colours for the same room
        x = self.space(E)
        i = rng.choice(len(x), min(60000, len(x)), p=w / w.sum())
        s = x[i]
        c = s[rng.choice(len(s), colors, replace=len(s) < colors)]      # a thin piece can have fewer places than colours (Exodus, piece 8: numpy stops)
        for _ in range(20):
            k = near(s, c)
            # Preserve sample order within each cluster, including ties and empty clusters.
            ordered = s[np.argsort(k, kind='stable')]
            ends = np.cumsum(np.bincount(k, minlength=colors))
            start = 0
            for j, end in enumerate(ends):
                if end > start:
                    c[j] = ordered[start:end].mean(0)
                start = end
        return c

    @staticmethod
    def space(E):
        """(brightness in steps, how red, how blue): differences are what the eye sees"""
        y = np.maximum(E @ np.array([.3, .6, .1]), 2e-3)
        return np.column_stack([np.log2(y), 2.5 * (E[:, 0] / y - 1).clip(-1, 2.3), 1.2 * (E[:, 2] / y - 1).clip(-1, 4)]).astype(np.float32)

    @staticmethod
    def color(x):
        y = 2.0 ** x[:, 0]
        r, b = (x[:, 1] / 2.5 + 1) * y, (x[:, 2] / 1.2 + 1) * y
        return np.maximum(np.column_stack([r, (y - .3 * r - .1 * b) / .6, b]), 0)

    def at(self, p, n, part=400000, split=False):
        """light at places p on walls with normals n. split = lamps and sky apart (6 numbers), so the sky can be changed later"""
        o = []
        for i in range(0, len(p), part):
            t = time.time()
            a, b = p[i:i + part].astype(np.float64), n[i:i + part].astype(np.float64)
            g = self.gather(a, b, 2)
            g[:, :3] += self.first(a, b)
            o.append(g if split else g[:, :3] + g[:, 3:])
            self.log('light at %d of %d places, %.0f s' % (min(len(p), i + part), len(p), time.time() - t))
        return np.concatenate(o)


def textured(mp, lo, hi, cap=512, log=print):
    """everything that can be seen: corners, texture places, number of the material, pictures (linear, with holes in the 4th channel)"""
    from PIL import Image
    P, U, K, cache, no, pic = [], [], [], {}, {}, []
    for nd in mp.j['nodes']:
        if nd.get('name', '').startswith('sky_'):                                # Call of Duty's sky sheet: the view gets its sky from sky_behind()
            continue
        if 'mesh' not in nd:
            continue
        M = R.matrix(nd)
        for q in mp.j['meshes'][nd['mesh']]['primitives']:
            a = mp.j['accessors'][q['attributes']['POSITION']]
            c = np.array([[x, y, z] for x in (a['min'][0], a['max'][0]) for y in (a['min'][1], a['max'][1]) for z in (a['min'][2], a['max'][2])]) @ M[:3, :3].T + M[:3, 3]
            if (c.min(0) > hi).any() or (c.max(0) < lo).any():
                continue
            gm = mp.j['materials'][q['material']]
            n, m = gm['name'], mp.mats.get(gm['name']) or {}
            if m.get('alpha') == 'blend' or 'decal' in n or 'skybox' in n or R.undrawn(m, n):
                continue
            if n not in no:
                im = R.bake(mp, m, gm, cap) or Image.new('RGB', (4, 4), (110, 105, 95))
                h = R.holes(mp, m)[1]
                al = np.ones(im.size[::-1], np.float32) if h is None else np.asarray(Image.fromarray((h * 255).astype(np.uint8)).resize(im.size), np.float32) / 255
                no[n] = len(pic)
                pic.append(np.dstack([(np.asarray(im.convert('RGB'), np.float32) / 255) ** 2.2, al]))
            _r = R.prim(mp, q, 0, M, cache, with_extras=True)                      # UCE-1213: extras carried
            v, _n, uv, t = _r[0], _r[1], _r[2], _r[3]
            P.append((v.astype(float) @ M[:3, :3].T + M[:3, 3])[t].astype(np.float32)); U.append(uv[t].astype(np.float32)); K.append(np.full(len(t), no[n]))
    log('%d triangles, %d materials in the picture' % (sum(map(len, P)), len(pic)))
    return np.concatenate(P), np.concatenate(U), np.concatenate(K), pic


def picture(li, mp, eye, look, out, size=(960, 540), fov=80, gain=4.0, cap=512):
    """the place as BO3 shows it, as far as its lamps and textures tell: compare this with BO7 (no shine, fog or bloom)"""
    from PIL import Image
    P, U, K, pic = textured(mp, li.lo - 300, li.hi + 300, cap, li.log)
    sc = Scene(P)
    W, H = size
    e = np.array(eye, float); f = np.array(look, float) - e; f /= np.linalg.norm(f); s = np.cross(f, [0, 0, 1]); s /= np.linalg.norm(s); u = np.cross(s, f)
    x, y = np.meshgrid((np.arange(W) + .5) / W * 2 - 1, 1 - (np.arange(H) + .5) / H * 2)
    w = np.tan(np.radians(fov / 2))
    d = f + s * (x[..., None] * w) + u * (y[..., None] * w * H / W)
    d = (d / np.linalg.norm(d, axis=2)[..., None]).reshape(-1, 3)
    o, todo = np.repeat(e[None], len(d), 0), np.arange(len(d))
    al, pos, nor = np.zeros((len(d), 3)), np.zeros((len(d), 3)), np.zeros((len(d), 3))
    sky = np.ones(len(d), bool)
    for _ in range(6):                                                       # through the holes of fences and torn cloth
        t, far = sc.hit(o[todo], d[todo])
        i = np.flatnonzero(t >= 0)
        if not len(i):
            break
        j, t = todo[i], t[i]
        q = o[j] + d[j] * far[i][:, None]
        a, b, c = P[t, 0].astype(float), P[t, 1].astype(float), P[t, 2].astype(float)
        n = np.cross(b - a, c - a); A = (n * n).sum(1) + 1e-12
        wa, wb = (np.cross(c - b, q - b) * n).sum(1) / A, (np.cross(a - c, q - c) * n).sum(1) / A
        uv = U[t, 0] * wa[:, None] + U[t, 1] * wb[:, None] + U[t, 2] * (1 - wa - wb)[:, None]
        col = np.zeros((len(t), 4), np.float32)
        for k in np.unique(K[t]):
            z, p = K[t] == k, pic[k]
            g = (np.nan_to_num(uv[z]) % 1 * [p.shape[1], p.shape[0]]).astype(int) % [p.shape[1], p.shape[0]]
            col[z] = p[g[:, 1], g[:, 0]]
        n /= np.sqrt(A)[:, None]
        n = np.where(((n * d[j]).sum(1) > 0)[:, None], -n, n)
        ok = col[:, 3] > .5
        al[j[ok]], pos[j[ok]], nor[j[ok]], sky[j[ok]] = col[ok, :3], q[ok], n[ok], False
        o[j[~ok]] = q[~ok] + d[j[~ok]] * .3
        todo = j[~ok]
        if not len(todo):
            break
    E = np.zeros((len(d), 3))
    E[~sky] = li.at(pos[~sky], nor[~sky])
    E = E.reshape(H, W, 3)
    pp, nn = pos.reshape(H, W, 3), nor.reshape(H, W, 3)
    E = np.log(E + 1e-3)
    for step in (1, 2, 4, 8, 16, 1, 2):                                      # the few rays make grain: neighbours on the same wall share their light
        s, ws = E * .4, np.full((H, W, 1), .4)
        for a, b in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1)):
            q = np.roll(E, (a * step, b * step), (0, 1))
            dp = np.roll(pp, (a * step, b * step), (0, 1)) - pp
            w_ = np.clip((np.roll(nn, (a * step, b * step), (0, 1)) * nn).sum(2), 0, 1) ** 8 * (abs((dp * nn).sum(2)) < 6) * np.exp(-abs(q - E).mean(2) / 2.5)
            s += q * w_[..., None]; ws += w_[..., None]
        E = s / ws
    E = np.exp(E) - 1e-3
    E = E.reshape(-1, 3) * gain
    E = E / (1 + E.max(1)[:, None])
    im = np.where(sky[:, None], .9, E * al * 1.6)
    Image.fromarray((np.clip(im, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8).reshape(H, W, 3)).save(out)


if __name__ == '__main__':
    a = argparse.ArgumentParser()
    a.add_argument('glb'); a.add_argument('--box', type=float, nargs=6, required=True); a.add_argument('--rays', type=int, default=16)
    a.add_argument('--sky', nargs='+', default=['.55', '.62', '.75'], help='r g b, or the sky picture and its strength'); a.add_argument('--eye', type=float, nargs=3, required=True); a.add_argument('--look', type=float, nargs=3, required=True)
    a.add_argument('--gain', type=float, default=4); a.add_argument('--show', required=True, help='picture of the place with its BO3 textures in this light')
    o = a.parse_args()
    picture(Light(o.glb, o.box[:3], o.box[3:], o.rays, [o.sky[0], float(o.sky[1])] if len(o.sky) == 2 else [float(x) for x in o.sky]), R.Map(o.glb), o.eye, o.look, o.show, gain=o.gain)
