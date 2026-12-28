r"""bw_linker.py: the Blackwing Linker. Our own code turns models (.cast) and pictures into a BO7 pack (.ff). No other linker is started or needed.

    py -3.12 tools\bw_linker.py link --name kmod_my_mod --materials materials.json --model my_model=my_model.cast --out folder
    py -3.12 tools\bw_linker.py check my.ff
    import bw_linker; bw_linker.linker_build(None, None, zone, materials_json, [{'name':..., 'cast':...}], build_folder)     same call as custom_ff_core.linker_build

What it makes: pictures (BC3), plain and glowing materials, models with one bone or a whole skeleton, the list that makes the models known to BO7.
What it does not make: animations, effects, collision, worlds. It says so instead of leaving something out.
The whole pack is made in one pass in memory, so the time grows with the size and not with the number of models times the size.
Every pack is opened again with a second reader and compared with the source before it gets its final name.
The format was read from packs made for our own models. No code or file of another linker is in here; the settings BO7 uses for a solid lit
surface are not in here either: `bw_linker.py learn some.ff` reads them once from a pack on this PC (bw_linker_values.bin). The place of the publisher signature holds filler, so a pack loads only through a mod loader that skips that check. NOT YET PLAYED IN BO7: STATUS says when that changes."""
import argparse, hashlib, json, math, os, struct, sys, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (HERE, os.path.join(HERE, 're')):
    if _p not in sys.path: sys.path.insert(0, _p)
import bo7_ff_writer as W
import bw_bc7 as B
from bw_cast_tree import read_cast_tree

VERSION = '1.0'; STATUS = 'tested on files, never played in BO7'
U64 = (1 << 64) - 1; TOP = 1 << 63; HERE_PTR = 0x7000000000000000; KEY = 0x0C0DE00000000000
M21 = (1 << 21) - 1
TYPE = dict(image=0xB35135FA, material=0xD2E4D060, xmodelsurfs=0xC69EB639, xmodel=0xDDC67364, netconststrings=0xBA632397)
CAST = dict(model=0x6C646F6D, mesh=0x6873656D, material=0x6C74616D, skeleton=0x6C656B73, bone=0x656E6F62)
MAX_VERTS, MAX_FACES, CLUSTER, LOCALS = 6000, 8000, 64, 128          # BO7 draws points numbered 8192 and up in the wrong place; a cluster is always 64 triangles

BIGGEST = 236 << 20

class LinkError(ValueError): pass


# ------------------------------------------------------------------------------ names
def asset_id(name):
    """BO7's 63 bit id of an asset name"""
    x = 0x47F5817A5EF961BA
    for c in name.lower().encode('utf-8'): x = ((x ^ c) * 0x100000001B3) & U64
    return x & ~TOP


def bone_id(name):
    x = 0xCBF29CE484222325
    for c in name.lower().encode('utf-8'): x = ((x ^ c) * 0x100000001B3) & U64
    return x


# ------------------------------------------------------------------------------ pictures
def _open(path):
    from PIL import Image
    if not os.path.isfile(path): raise LinkError('picture not found: %s' % path)
    with Image.open(path) as im: return im.convert('RGBA')


def _size(im, want=None):
    from PIL import Image
    p2 = lambda n: 1 << max(2, min(12, math.ceil(math.log2(max(1, n)) - 1e-9))); want = want or (p2(im.width), p2(im.height))
    return im if im.size == want else im.resize(want, Image.LANCZOS)


_LIN = np.where(np.arange(256) / 255 <= .04045, np.arange(256) / 255 / 12.92, ((np.arange(256) / 255 + .055) / 1.055) ** 2.4).astype(np.float32)


def _screen(x): return np.where(x <= .0031308, x * 12.92, 1.055 * np.maximum(x, 1e-9) ** (1 / 2.4) - .055)
def _u8(x): return np.rint(np.clip(x, 0, 1) * 255).astype(np.uint8)


def levels(a, colour):
    """uint8 (h, w, 4) -> all sizes down to 1 x 1; colour is averaged as light, everything else as numbers"""
    x = a.astype(np.float32) / 255
    if colour: x[..., :3] = _LIN[a[..., :3]]
    out = [a]
    while max(x.shape[:2]) > 1:
        if x.shape[0] > 1: x = (x[0::2] + x[1::2]) * .5
        if x.shape[1] > 1: x = (x[:, 0::2] + x[:, 1::2]) * .5
        out.append(np.dstack([_u8(_screen(x[..., :3])), _u8(x[..., 3])]) if colour else _u8(x))
    return out


def image_record(name, a, colour):
    lv = levels(a, colour); data = B.chain(lv, 'bc3', threads=4); h, w = a.shape[:2]
    return struct.pack('<QQIIII4H', asset_id(name), 0, 0, 0x803, len(data), 0, w, h, 1, 1) + bytes((1, 1, 0x2E if colour else 0x2D, 0x33, len(lv), 0, 0, 0x7F)) + struct.pack('<QQ', 0, HERE_PTR) + data


def material_pictures(row):
    """one row of materials.json -> [(ending, picture, is it colour)]"""
    if row.get('alpha', 'opaque') != 'opaque': raise LinkError('%s: see-through materials are not made yet (alpha %s)' % (row['name'], row['alpha']))
    if not row.get('albedo'): raise LinkError('%s has no colour picture' % row['name'])
    col = np.asarray(_size(_open(row['albedo']['path']))).copy(); col[..., 3] = 255
    nr = row.get('normal')
    if nr and nr.get('encoding', 'xy') not in ('xy', 'xyz'): raise LinkError('%s: normal encoding %s is not known' % (row['name'], nr['encoding']))
    first = next((row[k] for k in ('normal', 'roughness', 'occlusion') if row.get(k)), None)
    base = _size(_open(first['path'])) if first else None; size = base.size if base else (4, 4)
    def one(k, empty):
        s = row.get(k)
        if not s: return np.full(size[::-1], empty, np.uint8)
        v = np.asarray(_size(_open(s['path']), size))[..., 'rgba'.index(s.get('channel', 'r'))]
        return 255 - v if s.get('invert') else v
    n = np.asarray(_size(_open(nr['path']), size)) if nr else np.full((size[1], size[0], 4), 128, np.uint8)
    nog = np.dstack([255 - one('roughness', 153), n[..., 1], one('occlusion', 255), n[..., 0]])        # gloss, relief y, dark corners, relief x
    out = [('_c', col, True), ('_n', nog, False)]
    if row.get('emissive'): e = np.asarray(_size(_open(row['emissive']['path']))).copy(); e[..., 3] = 255; out.append(('_e', e, True))
    return out


# ------------------------------------------------------------------------------ materials
VALUES_FILE = os.path.join(HERE, 'bw_linker_values.bin')      # the settings BO7 uses for a solid lit surface. They come from BO7, so they are not part of this code: learn() reads them from a pack on this PC


def learn(ff, to=None):
    """takes the settings of a plain solid material out of a pack (.ff) you have -> 504 bytes without names and without that pack's own pictures; writes them to `to`"""
    import bo7_map_inspect as I
    with open(ff, 'rb') as f: b = f.read()
    raw = W.raw_of(b, W.parse(b))
    for a in I.Zone(raw, strict=False).of('material'):
        v = bytearray(raw[a['offset']:a['offset'] + a['size']])
        if len(v) != 504 or (v[0x6D], v[0x8F], v[0x149]) != (6, 0, 65): continue
        v[:0x10] = bytes(0x10); v[0xB8:0xC8] = bytes(0x10)
        if to:
            with open(to, 'wb') as f: f.write(v)
        return bytes(v)
    raise LinkError('%s has no plain solid material (504 bytes) to learn from' % ff)


def _values():
    try:
        with open(VALUES_FILE, 'rb') as f: v = f.read()
    except OSError: v = b''
    if len(v) != 504: raise LinkError('the material settings are not on this PC yet. Take them once from a pack that has a plain solid model:  bw_linker.py learn some.ff')
    return v


WHITE_GLOW = bytes.fromhex('c0031e78')


def material_record(name, colour, surface, glow=None):
    """504 bytes, with a glow picture 512"""
    b = bytearray(_values()); struct.pack_into('<QQ', b, 0, asset_id(name), asset_id(name)); struct.pack_into('<QQ', b, 0xB8, colour | TOP, surface | TOP)
    if glow is not None: b[0x6D] = 7; b[0x8F] = 6; b[0x149] = 0x43; b[0xD0:0xD0] = struct.pack('<Q', glow | TOP)
    return b


# ------------------------------------------------------------------------------ models
def _kids(n, kind): return [k for k in n['kids'] if k['id'] == CAST[kind]]
def _f(p, k, w):
    if k not in p: raise LinkError('a mesh has no "%s"' % k)
    return np.asarray(p[k], np.float64).reshape(-1, w)


def read_model(path):
    """.cast -> {bones: [(name, parent, place, turn)], meshes: [...]}"""
    root = read_cast_tree(path, LinkError)
    if not root['kids'] or root['kids'][0]['id'] != CAST['model']: raise LinkError('%s holds no model' % path)
    m = root['kids'][0]; mats = {k['hash']: k['props'].get('n') for k in _kids(m, 'material')}; sk = _kids(m, 'skeleton'); bones = []
    for k in (_kids(sk[0], 'bone') if sk else []):
        p = k['props']; par = int(np.asarray(p['p']).reshape(-1)[0]) if 'p' in p else -1; par = -1 if par in (0xFFFFFFFF, -1) else par
        bones.append((p['n'], par, np.asarray(p.get('lp', [0, 0, 0]), np.float64).reshape(3), np.asarray(p.get('lr', [0, 0, 0, 1]), np.float64).reshape(4)))
    bones = bones or [('tag_origin', -1, np.zeros(3), np.array([0, 0, 0, 1.]))]
    if len(bones) > 255: raise LinkError('%d bones, a model has at most 255' % len(bones))
    if bones[0][1] != -1 or any(not 0 <= b[1] < i for i, b in enumerate(bones) if i): raise LinkError('the bones need one root and every parent before its child')
    out = []
    for k in _kids(m, 'mesh'):
        p = k['props']; vp, vn, uv = _f(p, 'vp', 3), _f(p, 'vn', 3), _f(p, 'u0', 2); f = np.asarray(p['f']).astype(np.int64).reshape(-1, 3); n = len(vp)
        if len(vn) != n or len(uv) != n: raise LinkError('%s: points, directions and picture places have different counts' % p.get('n'))
        if len(f) and (f.min() < 0 or f.max() >= n): raise LinkError('%s: a triangle names a point that is not there' % p.get('n'))
        if not all(np.isfinite(x).all() for x in (vp, vn, uv)): raise LinkError('%s holds numbers that are none' % p.get('n'))
        mi = int(np.asarray(p['mi']).reshape(-1)[0]) if 'mi' in p else 0
        wb, wv = (np.asarray(p['wb']).astype(np.int64).reshape(n, mi), np.asarray(p['wv'], np.float64).reshape(n, mi)) if mi and 'wb' in p else (np.zeros((n, 1), np.int64), np.ones((n, 1)))
        if wb.max(initial=0) >= len(bones): raise LinkError('%s hangs on a bone that is not there' % p.get('n'))
        mat = mats.get(int(np.asarray(p['m']).reshape(-1)[0])) if 'm' in p else None
        f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
        if not mat: raise LinkError('%s: a mesh has no material' % p.get('n'))
        if len(f): out.append(dict(name=p.get('n'), vp=vp, vn=vn, uv=uv, f=f, wb=wb, wv=wv, mat=mat))
    if not out: raise LinkError('%s has no triangles' % path)
    return dict(bones=bones, meshes=out)


def _first_use(f):
    """-> old numbers in the order they are first used, and the triangles with the new numbers"""
    u, at, inv = np.unique(f.reshape(-1), return_index=True, return_inverse=True); order = np.argsort(at, kind='stable'); rank = np.empty(len(u), np.int64); rank[order] = np.arange(len(u))
    return u[order], rank[inv].reshape(-1, 3)


def near(P, f):
    """the triangles in an order where neighbours stand together: halved along the longest side, always cut at a full cluster. BO7 leaves out whole clusters it cannot see, so tight ones save work"""
    c = P[f].mean(1); out, todo = [], [np.arange(len(f))]
    while todo:
        q = todo.pop()
        if len(q) <= CLUSTER: out.append(np.sort(q)); continue
        x = c[q]; o = q[np.argsort(x[:, np.ptp(x, axis=0).argmax()], kind='stable')]; n = (len(q) // CLUSTER + 1) // 2 * CLUSTER; todo += [o[n:], o[:n]] if n < len(q) else [o]
    return f[np.concatenate(out)]


def split(P, f):
    """a mesh too big for one surface -> pieces; inside a piece neighbours stand together"""
    out, at = [], 0
    while at < len(f):
        q = f[at:at + MAX_FACES]; _u, first = np.unique(q.reshape(-1), return_index=True); first.sort()
        if len(first) > MAX_VERTS: q = q[:max(1, first[MAX_VERTS] // 3)]
        out.append(near(P, q)); at += len(q)
    return out


def _pieces(n, e):
    """for every point the lowest number in its connected piece"""
    lab = np.arange(n)
    while True:
        a, b = lab[e[:, 0]], lab[e[:, 1]]; low = np.minimum(a, b)
        if (a == b).all(): return lab
        np.minimum.at(lab, a, low); np.minimum.at(lab, b, low)
        while True:
            up = lab[lab]
            if (up == lab).all(): break
            lab = up


def near_tiles(uv, f):
    """moves every connected piece of the picture map by whole tiles toward 0..1: BO7 keeps picture places as half numbers, which are exact only near 0"""
    if uv.min() > -2 and uv.max() < 3: return uv
    n = len(uv); e = np.concatenate([f[:, :2], f[:, 1:]]); lab = _pieces(n, e); k = n
    lo, hi = np.full((k, 2), np.inf), np.full((k, 2), -np.inf); np.minimum.at(lo, lab, uv); np.maximum.at(hi, lab, uv); return uv - np.rint((lo + hi) / 2 - .5)[lab]


def frames(P, N, uv, f):
    """a direction frame at every point: z = the normal, x = where the picture goes to the right -> packed u32"""
    ln = np.linalg.norm(N, axis=1); N = np.where(ln[:, None] > 1e-9, N / np.maximum(ln, 1e-9)[:, None], [0, 0, 1.])
    a, b = P[f[:, 1]] - P[f[:, 0]], P[f[:, 2]] - P[f[:, 0]]; s, t = uv[f[:, 1]] - uv[f[:, 0]], uv[f[:, 2]] - uv[f[:, 0]]; det = s[:, 0] * t[:, 1] - s[:, 1] * t[:, 0]
    d = (a * t[:, 1:] - b * s[:, 1:]) * np.sign(det)[:, None]; T = np.zeros_like(P)
    for i in range(3): np.add.at(T, f[:, i], d)
    T -= N * (T * N).sum(1)[:, None]; ln = np.linalg.norm(T, axis=1); side = np.where(np.abs(N[:, :1]) < .9, [1., 0, 0], [0, 1., 0]); side = side - N * (side * N).sum(1)[:, None]
    bad = ln < 1e-9 * np.maximum(1, np.abs(d).max(initial=0)); T = np.where(bad[:, None], side, T); T /= np.linalg.norm(T, axis=1)[:, None]; Y = np.cross(N, T)
    m = np.stack([T, Y, N], 2); w = np.stack([1 + m[:, 0, 0] - m[:, 1, 1] - m[:, 2, 2], 1 - m[:, 0, 0] + m[:, 1, 1] - m[:, 2, 2], 1 - m[:, 0, 0] - m[:, 1, 1] + m[:, 2, 2], 1 + m[:, 0, 0] + m[:, 1, 1] + m[:, 2, 2]], 1)
    k = w.argmax(1); a01, a02, a12 = m[:, 0, 1] + m[:, 1, 0], m[:, 0, 2] + m[:, 2, 0], m[:, 1, 2] + m[:, 2, 1]; x, y, z = m[:, 2, 1] - m[:, 1, 2], m[:, 0, 2] - m[:, 2, 0], m[:, 1, 0] - m[:, 0, 1]
    r = np.arange(len(P)); q = np.stack([np.stack([w[:, 0], a01, a02, x], 1), np.stack([a01, w[:, 1], a12, y], 1), np.stack([a02, a12, w[:, 2], z], 1), np.stack([x, y, z, w[:, 3]], 1)], 1)[r, k]
    q /= np.linalg.norm(q, axis=1)[:, None]; k = np.abs(q).argmax(1); q *= np.sign(q[r, k])[:, None]; rest = np.array([[1, 2, 3], [0, 2, 3], [0, 1, 3], [0, 1, 2]])[k]; v = q[r[:, None], rest] * math.sqrt(2)
    enc = np.clip(np.rint((v + 1) * [511.5, 511.5, 255.5]), 0, [1023, 1023, 511]).astype(np.uint32); return enc[:, 0] | enc[:, 1] << 10 | enc[:, 2] << 20 | k.astype(np.uint32) << 30


def unframe(u):
    """packed u32 -> (x, normal)"""
    u = u.astype(np.int64); v = np.stack([(u & 1023) / 511.5 - 1, (u >> 10 & 1023) / 511.5 - 1, (u >> 20 & 511) / 255.5 - 1], 1) / math.sqrt(2); w = np.sqrt(np.maximum(0, 1 - (v * v).sum(1))); k = u >> 30; q = np.zeros((len(u), 4)); r = np.arange(len(u))
    q[r[:, None], np.array([[1, 2, 3], [0, 2, 3], [0, 1, 3], [0, 1, 2]])[k]] = v; q[r, k] = w; x, y, z, w = q.T
    return np.stack([1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y)], 1), np.stack([2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)], 1)


def _pack21(P, mid, scale):
    q = np.clip(np.rint(((P - mid) / scale * .5 + .5) * M21), 0, M21).astype(np.uint64); return q, q[:, 0] | q[:, 1] << np.uint64(21) | q[:, 2] << np.uint64(42)


def clusters(f):
    """triangles in their order -> groups [(points, triangles with numbers inside the group)], each at most 64 triangles and 128 points"""
    out, at, n = [], 0, len(f)
    while at < n:
        q = f[at:at + CLUSTER]; u, t = _first_use(q)
        while len(u) > LOCALS: q = q[:-1]; u, t = _first_use(q)
        out.append((u, t)); at += len(q)
    return out


def bone_mask(bones):
    w = [0] * 8
    for b in bones: w[b >> 5] |= 1 << (31 - (b & 31))
    return struct.pack('<8I', *w)


def surface(s, f, skinned, scale, start):
    """one surface: its header (0xF0 bytes, without the shared pointer) and its data; `start` = where the data begins in the block of the mesh"""
    f = f[:, [0, 2, 1]]; wv = np.where(s['wv'] > 1e-6, s['wv'], 0); cnt = np.maximum(1, (wv > 0).sum(1))
    if cnt.max() > 8: raise LinkError('%s: a point hangs on %d bones, 8 is the most' % (s['name'], cnt.max()))
    old, t = _first_use(f); c = cnt[old]; order = np.argsort(c, kind='stable'); new = np.empty(len(old), np.int64); new[order] = np.arange(len(old)); old, t, c = old[order], new[t], c[order]; nv = len(old)   # points with one bone first, then two, ...
    P, N = s['vp'][old], s['vn'][old]; uv = near_tiles(s['uv'][old], t); lo, hi = P.min(0), P.max(0); mid, half = (lo + hi) / 2, (hi - lo) / 2
    q, xyz = _pack21(P, 0 if skinned else mid, scale if skinned else max(float(half.max()), 1e-6)); uv16 = np.clip(uv, -65504, 65504).astype('<f2'); fr = frames(P, N, uv, t[:, [0, 2, 1]])
    lst, tab, bits_, li, pk = [], [], [], 0, 0; groups = clusters(t)
    for i, (u, g) in enumerate(groups):
        g = np.concatenate([g, np.zeros((CLUSTER - len(g), 3), np.int64)]); n = len(u); b = (n - 1).bit_length(); e = q[u]
        word = 0
        for k, v in enumerate(g.reshape(-1).tolist()): word |= v << (k * b)
        size = (CLUSTER * 3 * b + 7) // 8; bits_.append(word.to_bytes(size, 'little')); pack = lambda v: int(v[0]) | int(v[1]) << 21 | int(v[2]) << 42
        tab.append(struct.pack('<QQIIII', pack(e.min(0)), pack(e.max(0)), i * CLUSTER | (CLUSTER - 1) << 24, li | (n - 1) << 24, pk, 0x10)); lst.append(u); li += n; pk += size
    lists = np.concatenate(lst).astype('<u2').tobytes(); lists += bytes(-len(lists) % 4); table = b''.join(tab); bits = b''.join(bits_) + bytes(8)
    o = np.argsort(-wv[old], axis=1, kind='stable')[:, :max(1, int(c.max()))]; wb, ww = np.take_along_axis(s['wb'][old], o, 1), np.take_along_axis(wv[old], o, 1); ww = ww / np.maximum(ww.sum(1), 1e-9)[:, None]; blend, counts, used = [], [0] * 8, set()
    for k in range(1, int(c.max()) + 1):
        r = c == k; counts[k - 1] = int(r.sum())
        for j in range(k): blend.append(np.stack([wb[r, j], np.rint(ww[r, j] * 65535).astype(np.int64) if j else np.zeros(r.sum(), np.int64)], 1).astype('<u2').tobytes()); used |= set(np.unique(wb[r, j]).tolist())
    blend = b''.join(blend); parts = [xyz.astype('<u8').tobytes(), uv16.tobytes(), fr.astype('<u4').tobytes(), b'\xff' * (4 * nv), lists, table, bits, blend]; at = [start]
    for p in parts: at.append(at[-1] + len(p))
    nc = len(groups); nt = nc * CLUSTER; data = b''.join(parts); mark = struct.unpack('<I', hashlib.sha256(data + s['name'].encode() + struct.pack('<I', start)).digest()[:4])[0] or 1; NO = 0xFFFFFFFF
    h = struct.pack('<HHHHIII', 0x402, nv, nt, nc, len(bits), 0, 0) + struct.pack('<IIII', nv, nt, nc, mark) + struct.pack('<8H', *counts) + struct.pack('<IIf', len(blend), 0, scale if skinned else -1.)
    h += struct.pack('<16I', at[0], at[1], at[2], at[4], at[5], at[6], at[3], NO, NO, NO, 0, 0, 0, NO, at[7], NO) + bytes(32) + bone_mask(used) + struct.pack('<6f', *mid, *half) + bytes(24)
    if len(h) != 0xF0: raise LinkError('surface header of %d bytes' % len(h))
    return h, data, used, dict(old=old, tris=len(f), lo=lo, hi=hi)


def _qmul(a, b): x, y, z, w = a; X, Y, Z, V = b; return np.array([w * X + x * V + y * Z - z * Y, w * Y - x * Z + y * V + z * X, w * Z + x * Y - y * X + z * V, w * V - x * X - y * Y - z * Z])
def _qrot(q, p): u = q[:3]; t = 2 * np.cross(u, p); return p + q[3] * t + np.cross(u, t)


def model_records(name, m, key, materials):
    """-> (surfaces record, model record)"""
    miss = sorted({s['mat'] for s in m['meshes']} - set(materials))
    if miss: raise LinkError('%s needs materials that are not in the list: %s' % (name, ', '.join(miss[:5])))
    bones = m['bones']; nb = len(bones); skinned = nb > 1; big = max(float(np.abs(s['vp'][np.unique(s['f'])]).max()) for s in m['meshes']); scale = np.float32(max(big, 1e-3) * 1.5)
    heads, blobs, mats, at, used, box = [], [], [], 0, set(), []
    for s in m['meshes']:
        for f in split(s['vp'], s['f']):
            h, d, u, info = surface(s, f, skinned, float(scale), at); heads.append(h); blobs.append(d); at += len(d); used |= u; mats.append(s['mat']); box.append((info['lo'], info['hi']))
    n = len(heads)
    if n > 0xFFFF: raise LinkError('%s has too many surfaces' % name)
    lo, hi = np.min([b[0] for b in box], 0), np.max([b[1] for b in box], 0); mid, half = (lo + hi) / 2, (hi - lo) / 2; radius = float(np.linalg.norm(np.abs(mid) + half)); mask = bone_mask(used); lod = asset_id(name + '_lod0')
    body = struct.pack('<QQQQHH', lod, HERE_PTR, KEY + key, 0, n, 0) + mask + bytes(4)
    for i, h in enumerate(heads):
        h = bytearray(h); struct.pack_into('<Q', h, 0x80, KEY + key | (0x1000000000000000 if i == 0 else 0)); body += h
    # the shared block belongs to the first surface, and stands behind all of the headers
    surfs = body + struct.pack('<QIIII', HERE_PTR, at, TOP >> 32, at, 0) + b''.join(blobs)
    # ---- the skeleton
    quat = np.array([b[3] / max(1e-9, np.linalg.norm(b[3])) for b in bones]); qi = np.rint(quat * 32767).astype(np.int64); place = np.array([b[2] for b in bones]); G, T = [], []
    for i, (_n, par, _p, _q) in enumerate(bones):
        q = qi[i] / 32767.; q = q / np.linalg.norm(q); G.append(q if par < 0 else _qmul(G[par], q)); T.append(place[i] if par < 0 else T[par] + _qrot(G[par], place[i]))
    lo_, hi_ = np.full((nb, 3), np.inf), np.full((nb, 3), -np.inf)
    for s in m['meshes']:
        v = np.unique(s['f']); P, wb, wv = s['vp'][v], s['wb'][v], s['wv'][v]
        for b in np.unique(wb[wv > 1e-6]).tolist():
            p = P[((wb == b) & (wv > 1e-6)).any(1)] - T[b]; q = G[b] * [-1, -1, -1, 1]; u = q[:3]; t = 2 * np.cross(u, p); p = p + q[3] * t + np.cross(u, t); lo_[b] = np.minimum(lo_[b], p.min(0)); hi_[b] = np.maximum(hi_[b], p.max(0))
    info = b''
    for b in range(nb):
        if np.isfinite(lo_[b, 0]): c, h = (lo_[b] + hi_[b]) / 2, (hi_[b] - lo_[b]) / 2; info += struct.pack('<7f', *c, *h, float(((np.abs(c) + h) ** 2).sum()))
        else: info += bytes(28)
    P_ = HERE_PTR; k = P_ if skinned else 0
    skel = bytes((nb, 1)) + bytes(0x4E) + struct.pack('<9Q', k, k, k, P_, P_, P_, P_, 0, 0)
    if skinned: skel += np.array([i - b[1] for i, b in enumerate(bones)][1:], '<u2').tobytes() + qi[1:].astype('<i2').tobytes() + place[1:].astype('<f4').tobytes()
    skel += bytes(nb) + b''.join(struct.pack('<8f', *G[i], *T[i], 2.) for i in range(nb)) + b''.join(struct.pack('<Q', bone_id(b[0])) for b in bones) + info
    head = struct.pack('<QQHBBHH4BIiffff', asset_id(name), P_, n, 1, 0, 0x10, 0, 7, 1, 0, 0, 0x32000004 | (0x40000 if skinned else 0), 0x2E73B6C0, 1., radius, radius, 0.)[:0x30] + struct.pack('<6f', *mid, *half)
    head += struct.pack('<IIfI', 0, 0x8040, 16., 0) + struct.pack('<QQQ', P_, P_, P_) + bytes(24) + struct.pack('<QQQ', P_, P_, P_) + bytes(56)
    if len(head) != 0xD8: raise LinkError('model header of %d bytes' % len(head))
    rec = head + name.encode('ascii') + b'\0' + bytes(32) + skel + bytes(56) + b''.join(struct.pack('<Q', asset_id(x) | TOP) for x in mats) + struct.pack('<QQfffHH', lod | TOP, 0, 1e6, 1e6, 1e6, n, 0) + mask + bytes(8) + struct.pack('<f', 1.) * n
    return surfs, rec, dict(name=name, surfaces=n, bones=nb, triangles=int(sum(len(s['f']) for s in m['meshes'])), points=int(sum(struct.unpack_from('<H', h, 2)[0] for h in heads)))


# ------------------------------------------------------------------------------ the pack
_HEAD = struct.pack('<8s5I', b'IWffa100', 0x19, 1, 0x40001, 0, 0) + bytes.fromhex('83ba671483bae70f83ba9407055adda73657003f') + bytes(8)
ROOM = [0, 57246134, 96796566, 54963954, 0, 0, 0, 0, 0, 0, 65536, 54469094, 0, 0, 0, 125663043]       # memory BO7 sets aside for the pack, the values of every pack that ever loaded for us
_TAFA = [(0xFD3D473D, '010000001bfe7935d74f9e623faf9951fcc877978c9fbe01'), (0x671833C0, '89e20100'), (0x6A1A96E4, '0e970100'), (0xB1EB41E6, 'd86e80aa10a96381'), (0x803010A3, '055adda73657003f0000000000000000'), (0xD4CB9F1B, '00000000'), (0xAB2C5C98, '0000000000000000')]


def _filler(what, n):
    """bytes for the places of the publisher signature: they only have to be there, nobody can sign for the publisher"""
    return b''.join(hashlib.sha256(b'Blackwing Linker ' + what.encode() + struct.pack('<I', i)).digest() for i in range((n + 31) // 32))[:n]


def container(raw, zone):
    h = bytearray(_HEAD); h += struct.pack('<QQ', len(raw), 0x70479) + struct.pack('<16Q', *ROOM); h += bytes(0xE0 - len(h)); fs = bytearray(_filler(zone + ' header', 0x4000)); fs[:12] = b'IWffs100' + bytes(4); fs[0x12C:0x170] = bytes(0x44)
    return W.write(raw, zone, bytes(h), [(e, bytes.fromhex(d)) for e, d in _TAFA], _filler(zone + ' signature', 256), b'', bytes(fs))


def assemble(assets, names):
    """assets: [(type, record)], names: the models BO7 has to know -> the raw zone"""
    n = len(assets); P_ = HERE_PTR; b = struct.pack('<QQQQIIQ', len(names) + 1, P_, n, P_, 0, n, P_) + struct.pack('<Q', 0) + struct.pack('<Q', P_) * len(names) + b''.join(x.encode('ascii') + b'\0' for x in names)
    return b + b''.join(struct.pack('<IIQ', TYPE[t], 0, U64) for t, _r in assets) + b''.join(bytes(r) for _t, r in assets)


def names_record(zone, names):
    return struct.pack('<QIBBHIIIIQ', asset_id('blackwing_names_' + zone), 0, 1, 0, 0, 0, len(names), 0xFFFFFFFF, 0, HERE_PTR) + struct.pack('<Q', HERE_PTR) * len(names) + b''.join(x.encode('ascii') + b'\0' for x in names)


def _good_name(x, what, most):
    if not x or len(x) > most or not all(c.isascii() and (c.isalnum() or c in '_-') for c in x) or x != x.lower() and what == 'model': raise LinkError('%s name "%s": small letters, digits, _ and -, at most %d signs' % (what, x, most))


def link(zone, rows, models, out, patch=None, log=print):
    """zone name, rows of materials.json, models [{'name', 'cast'}] -> (path of the .ff, report). patch(material name, its bytes) may change values, not the size"""
    t0 = time.time(); _good_name(zone, 'pack', 63); seen = set()
    for m in models: _good_name(m['name'], 'model', 63)
    for x in [m['name'] for m in models] + [r['name'] for r in rows]:
        if x.lower() in seen: raise LinkError('the name %s is there twice' % x)
        seen.add(x.lower())
    if not models: raise LinkError('no models to link')
    assets, have, ids, pics, recs = [], {}, {}, 0, []
    for r in rows:
        q = [None, None, None]
        for i, (end, a, colour) in enumerate(material_pictures(r)):
            k = hashlib.sha256(a.tobytes() + struct.pack('<II?', *a.shape[:2], colour)).digest()
            if k not in have: assets.append(('image', image_record(r['name'] + end, a, colour))); have[k] = asset_id(r['name'] + end); pics += len(assets[-1][1])
            q[i] = have[k]
        b = material_record(r['name'], *q); n = len(b)
        if patch: patch(r['name'], b)
        if len(b) != n: raise LinkError('a material must keep its size')
        assets.append(('material', bytes(b))); ids[r['name']] = 1
    log('  %d materials, %d different pictures, %.1f MB' % (len(rows), len(have), pics / 1e6))
    for i, m in enumerate(models, 1):
        s, x, info = model_records(m['name'], read_model(m['cast']), i, ids); assets += [('xmodelsurfs', s), ('xmodel', x)]; recs.append(info); log('  model %d/%d %s: %d triangles, %d surfaces, %d bones' % (i, len(models), m['name'], info['triangles'], info['surfaces'], info['bones']))
    names = [m['name'] for m in models]; assets.append(('netconststrings', names_record(zone, names))); raw = assemble(assets, names); ff = container(raw, zone); os.makedirs(out, exist_ok=True); path = os.path.join(out, zone + '.ff'); tmp = path + '.part'
    problems = check(ff, zone, raw, models)
    if len(ff) > BIGGEST: log('  NOTE: %d MB. The biggest pack that ever ran in BO7 had %d MB: better split it' % (len(ff) >> 20, BIGGEST >> 20))
    if problems: raise LinkError('the finished pack does not pass its own check: ' + '; '.join(problems[:5]))
    with open(tmp, 'wb') as f: f.write(ff)
    os.replace(tmp, path); rep = dict(linker='Blackwing Linker ' + VERSION, status=STATUS, zone=zone, bytes=len(ff), sha256=hashlib.sha256(ff).hexdigest(), assets=len(assets), materials=len(rows), pictures=len(have), models=recs, seconds=round(time.time() - t0, 2), checked=True)
    with open(os.path.join(out, 'link_report.json'), 'w', encoding='utf-8') as f: json.dump(rep, f, indent=1)
    log('  %s: %.1f MB in %.1f s, opened again and compared with the source: right' % (zone + '.ff', len(ff) / 1e6, rep['seconds'])); return path, rep


# ------------------------------------------------------------------------------ the check: another reader, not the writer's own numbers
def _surfaces(d):
    n = struct.unpack_from('<H', d, 0x20)[0]; base = 0x48 + n * 0xF0 + 24; b = memoryview(d)[base:]
    for i in range(n):
        q = 0x48 + i * 0xF0; nv, nt, nc = struct.unpack_from('<3H', d, q + 2); scale = struct.unpack_from('<f', d, q + 0x3C)[0]; o = struct.unpack_from('<16I', d, q + 0x40); box = np.array(struct.unpack_from('<6f', d, q + 0xC0)); u = np.frombuffer(b, '<u8', nv, o[0])
        P = np.stack([(u >> np.uint64(21 * k)) & np.uint64(M21) for k in range(3)], 1).astype(float) * (2 / M21) - 1; P = P * scale if scale > 0 else P * box[3:].max() + box[:3]; F = []
        T = np.frombuffer(b, np.uint8, nc * 32, o[4]).reshape(-1, 32); lst = np.frombuffer(b, '<u2', (o[4] - o[3]) // 2, o[3])
        for t in T.tolist():
            c, f0, bits, pk = t[19] + 1, t[20] | t[21] << 8 | t[22] << 16, t[23].bit_length(), t[24] | t[25] << 8 | t[26] << 16 | t[27] << 24; a = np.unpackbits(np.frombuffer(b, np.uint8, (c * 3 * bits + 7) // 8, o[5] + pk), bitorder='little')[:c * 3 * bits].reshape(-1, bits)
            F.append(lst[f0 + a @ (1 << np.arange(bits))].reshape(-1, 3))
        F = np.concatenate(F).astype(np.int64); F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])]; cnt = struct.unpack_from('<8H', d, q + 0x24)
        w = np.frombuffer(b, '<u2', struct.unpack_from('<I', d, q + 0x34)[0] // 2, o[14]).reshape(-1, 2).astype(np.int64); W_ = np.zeros((nv, 8, 2), np.int64); at = v = 0
        for k, c in enumerate(cnt):
            for j in range(k + 1): W_[v:v + c, j] = w[at:at + c]; at += c
            W_[v:v + c, 0, 1] = 65535 - W_[v:v + c, 1:, 1].sum(1); v += c
        yield dict(P=P, F=F, uv=np.frombuffer(b, '<f2', nv * 2, o[1]).reshape(-1, 2).astype(float), frame=unframe(np.frombuffer(b, '<u4', nv, o[2])), weights=W_, step=2 * (scale if scale > 0 else box[3:].max()) / M21, nv=nv, nt=nt, nc=nc, counts=cnt, ends=v == nv and at == len(w))


def check(ff, zone=None, raw=None, models=None):
    """-> list of problems, empty = right. With models the triangles, places, directions and bones are compared with the .cast files"""
    import bo7_map_inspect as I
    out = []; c, facts = W.verify(ff); out += ['container: ' + k for k, v in c.items() if not v]
    if zone and facts['name'] != zone: out.append('the pack is called ' + facts['name'])
    got = W.raw_of(ff, W.parse(ff))
    if raw is not None and got != raw: out.append('the data is not what was written')
    z = I.Zone(got, strict=False)
    if z.error: return out + ['reader: ' + str(z.error)]
    known = {(a['type'], a['name'] & ~TOP) for a in z.assets}
    if sum(1 for a in z.assets) != len(known): out.append('an id is there twice')
    for a in z.of('material'):
        if len(set(struct.unpack_from('<2Q', got, a['offset'] + 0xB8)) & {0}) or any(('image', x & ~TOP) not in known for x in struct.unpack_from('<2Q', got, a['offset'] + 0xB8)): out.append('material %016x misses a picture' % a['name'])
    if models is None: return out
    by = {a['name'] & ~TOP: a for a in z.of('xmodelsurfs')}
    for m in models:
        a = by.get(asset_id(m['name'] + '_lod0'))
        if not a or ('xmodel', asset_id(m['name'])) not in known: out.append(m['name'] + ' is not in the pack'); continue
        S = list(_surfaces(bytes(got[a['offset']:a['offset'] + a['size']]))); src = read_model(m['cast']); i = 0
        for s in src['meshes']:
            if not np.array_equal(*(x[np.lexsort(x.T)] for x in (s['f'], np.concatenate(split(s['vp'], s['f']))))): out.append('%s: triangles were lost while sorting' % m['name'])
            for f in split(s['vp'], s['f']):
                r = S[i]; i += 1
                if len(r['F']) != len(f): out.append('%s: %d of %d triangles' % (m['name'], len(r['F']), len(f))); continue
                a_, b_ = r['F'].reshape(-1), f[:, [0, 2, 1]].reshape(-1); d = np.abs(r['P'][a_] - s['vp'][b_]).max()
                if d > r['step'] + 1e-4: out.append('%s: a point is %.4f away' % (m['name'], d))
                n = s['vn'][b_]; n = n / np.maximum(1e-9, np.linalg.norm(n, axis=1))[:, None]; ok = np.linalg.norm(s['vn'][b_], axis=1) > 1e-6
                if ok.any() and (r['frame'][1][a_] * n).sum(1)[ok].min() < .999: out.append('%s: a direction is wrong' % m['name'])
                u = r['uv'][a_] - s['uv'][b_]; e = np.abs(u - np.rint(u)).max()
                if e > max(.004, np.abs(r['uv']).max() / 1000): out.append('%s: a picture place is %.4f off' % (m['name'], e))
                if len(src['bones']) > 1:
                    A, B_ = np.zeros((2, len(a_), len(src['bones']))); q = np.arange(len(a_))
                    for j in range(8): np.add.at(A, (q, r['weights'][a_, j, 0]), r['weights'][a_, j, 1] / 65535)
                    for j in range(s['wb'].shape[1]): np.add.at(B_, (q, s['wb'][b_, j]), s['wv'][b_, j])
                    if np.abs(A - B_ / B_.sum(1)[:, None]).max() > .001: out.append('%s: a bone pulls with another strength' % m['name'])
                if not r['ends'] or r['nt'] != r['nc'] * CLUSTER: out.append('%s: a surface has wrong counts' % m['name'])
        if i != len(S): out.append('%s: %d surfaces, %d wanted' % (m['name'], len(S), i))
    return out


# ------------------------------------------------------------------------------ the call every Blackwing tool uses
def linker_build(linker, profile, zone, sidecar, models, build, log=print):
    """same call as custom_ff_core.linker_build; linker and profile are not needed and not touched"""
    import custom_ff_core as C
    C._require_development_allowed('the Blackwing Linker')
    with open(sidecar, encoding='utf-8') as f: rows = json.load(f)['materials']
    lines = []; os.makedirs(build, exist_ok=True)
    def say(t): lines.append(str(t)); log(t)
    say('Blackwing Linker %s (%s)' % (VERSION, STATUS))
    try: path, _r = link(zone, rows, models, os.path.join(build, 'blackwing_link'), C.MATERIAL_PATCH, say)
    except Exception as e: lines.append('NOT MADE: %s' % e); raise
    finally:
        with open(os.path.join(build, 'linker.log'), 'a', encoding='utf-8') as f: f.write('\n'.join(lines) + '\n')
    return path, os.path.join(build, 'blackwing_link', 'link_report.json')


def main(argv=None):
    p = argparse.ArgumentParser(description='Blackwing Linker %s: %s' % (VERSION, STATUS)); s = p.add_subparsers(dest='do', required=True)
    a = s.add_parser('link'); a.add_argument('--name', required=True); a.add_argument('--materials', required=True); a.add_argument('--model', action='append', required=True, help='name=file.cast'); a.add_argument('--out', required=True); a = s.add_parser('check'); a.add_argument('file'); a = s.add_parser('learn', help='read the material settings from a pack you have'); a.add_argument('file'); o = p.parse_args(argv)
    try:
        if o.do == 'learn': learn(o.file, VALUES_FILE); print('learned: ' + VALUES_FILE); return 0
        if o.do == 'check':
            with open(o.file, 'rb') as f: q = check(f.read())
            print('\n'.join(q) or 'right'); return 1 if q else 0
        with open(o.materials, encoding='utf-8') as f: rows = json.load(f)['materials']
        if any('=' not in x for x in o.model): raise LinkError('--model wants name=file.cast')
        link(o.name, rows, [dict(zip(('name', 'cast'), x.split('=', 1))) for x in o.model], o.out); return 0
    except (LinkError, W.BadZone, OSError) as e: print('NOT MADE: %s' % e); return 1


if __name__ == '__main__': sys.exit(main())
