r"""bo3_map_room_to_ff.py (12-04): a piece of an ORIGINAL BO3 map (GrayWolf map export: maps\<map>.glb + .materials.json + ..\images) -> custom
BO7 models in one zone (mod.ff) that Stock Mod Zones loads. Real BO3 geometry and textures, look only: no collision, no navmesh, no light.

  py -3.12 tools\bo3_map_room_to_ff.py <maps\zm_theater.glb> --folder bw_kino_lobby --box -425 -1890 40 425 -755 600 --origin 0 -1320 80 [--tris 350000] [--tex 512]

Box and origin are in BO3 units. Every model keeps the same origin: put all of them at the same place with the same angles.
Writes only into --out (default E: work folder). Never starts the game, never installs."""
import argparse, collections, hashlib, json, os, re, shutil, struct, sys, threading, zipfile
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from PIL import Image, ImageFilter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import custom_ff_core as C
import bw_gltf_transform as GT   # batch7: the one TRS/hierarchy/direction implementation
DT = {5120: 'i1', 5121: 'u1', 5122: 'i2', 5123: 'u2', 5125: 'u4', 5126: 'f4'}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}


class Map:
    def __init__(self, path):
        self.path = path
        with open(path, 'rb') as f:
            f.read(12)
            n, _ = struct.unpack('<II', f.read(8))
            self.j = json.loads(f.read(n))
            bn, _ = struct.unpack('<II', f.read(8))
            off = f.tell()
        self.b = np.memmap(path, dtype=np.uint8, mode='r', offset=off, shape=(bn,))
        with open(os.path.splitext(path)[0] + '.materials.json', encoding='utf-8') as f:
            rows = json.load(f)['materials']
        self.mats = {}
        for m in rows:                                                       # batch6: a name-keyed dict used to let a later row silently rebind an earlier material
            if m['name'] in self.mats and self.mats[m['name']] != m:
                raise C.BadInput('materials.json: two different materials named %r; refusing an ambiguous binding' % m['name'])
            self.mats[m['name']] = m
        for n, m in self.mats.items():
            self.mats[n] = self.water(m)

    def water(self, m):
        """12-26: BO3's moving water has no colour picture of its own (its colour comes out of a film), so the flow map was taken: water in all colours of the
        rainbow (Shi No Numa). The still of that film is beside it as .._color_c; it is the murky water BO3 shows"""
        if 'lit_water_sim' not in str(m.get('techset')) or (m.get('albedo') or {}).get('path'):
            return m
        for s in m.get('sources') or []:
            p = s.get('path') or ''
            if p.endswith('_color_c.png') and os.path.isfile(os.path.normpath(os.path.join(os.path.dirname(self.path), p))):
                return {**m, 'albedo': {'path': p}, 'alpha': 'opaque'}
        return m

    def acc(self, i):
        a = self.j['accessors'][i]
        if a.get('sparse'):                                                  # batch6: sparse overrides were silently ignored; no reader for them here
            raise C.BadInput('accessor %d is sparse; this converter has no sparse reader and will not drop the overrides' % i)
        v, c, d = self.j['bufferViews'][a['bufferView']], NC[a['type']], np.dtype(DT[a['componentType']])
        o = v.get('byteOffset', 0) + a.get('byteOffset', 0)
        stride = v.get('byteStride') or c * d.itemsize                       # batch6: interleaved views used to be read as tightly packed
        if stride == c * d.itemsize:
            r = np.frombuffer(self.b[o:o + a['count'] * c * d.itemsize].tobytes(), d)
            return r.reshape(-1, c) if c > 1 else r
        raw = self.b[o:o + stride * (a['count'] - 1) + c * d.itemsize].tobytes() if a['count'] else b''
        r = np.ndarray((a['count'], c), d, raw, 0, (stride, d.itemsize)).copy()
        return r if c > 1 else r[:, 0]

    def img(self, rel):
        # A missing slot is represented by "-". Do not open the substitution table for it.
        if rel == '-':
            return None
        p = os.path.normpath(os.path.join(os.path.dirname(self.path), rel))
        if os.path.isfile(p):
            return p
        with _SUB_LOCK:                                                      # it writes stand-in pictures; several materials are made at once
            return substitute(p)


SUBS, SUBS_OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'own_map_texture_subs.json'), r'E:\zm_bo7_propmatch\gw\_subs'


_SUB_LOCK = threading.Lock()


def substitute(p):
    """12-06: a BO3 colour picture GrayWolf never exported -> the closest real picture of the same map (data/own_map_texture_subs.json), else None (= grey)"""
    try:
        with open(SUBS, encoding='utf-8') as f:
            s = json.load(f).get(os.path.basename(p))
    except (OSError, ValueError):
        return None
    if isinstance(s, dict) and s.get('color') and not s.get('use'):          # no fitting picture (atlas with another layout): one plain colour
        out = os.path.join(SUBS_OUT, os.path.basename(p))
        if not os.path.isfile(out):
            from PIL import Image
            os.makedirs(SUBS_OUT, exist_ok=True)
            Image.new('RGBA', (64, 64), tuple(int(255 * v) for v in (list(s['color'][:3]) + [s['color'][3] if len(s['color']) > 3 else 1]))).save(out + '.tmp.png')   # batch6: a stated 4th value is alpha, not dropped
            os.replace(out + '.tmp.png', out)
        return out
    if not isinstance(s, dict) or not s.get('use'):
        return None
    q = os.path.join(os.path.dirname(p), s['use'])
    if not os.path.isfile(q):
        return None
    if not s.get('tint'):
        return q
    out = os.path.join(SUBS_OUT, os.path.basename(p))
    if not os.path.isfile(out):
        from PIL import Image
        os.makedirs(SUBS_OUT, exist_ok=True)
        with Image.open(q) as im:
            a = np.asarray(im.convert('RGBA'), np.float32)
        a[..., :3] = a[..., :3] * np.array(s['tint'][:3], np.float32)        # batch6: tint the colour only; alpha goes through verbatim
        Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(out + '.tmp.png')
        os.replace(out + '.tmp.png', out)
    return out


def matrix(nd):
    """LOCAL node matrix (batch7: column-major matrix OR TRS, was matrix-only with TRS
    silently read as identity). collect() uses GT.world_matrix, parents included."""
    return GT.local_matrix(nd)


# ---- batch6 (ZERO NATIVE RED): per-vertex attributes beyond position/normal/TEXCOORD_0 ----
# An "extras" dict carries them under the documented CAST names: u1.. (TEXCOORD_1..),
# c0.. (COLOR_0.., VEC4; glTF VEC3 colour has alpha 1 by definition), vt (TANGENT,
# kept VEC4 when the source is VEC4 -- CAST vt is VEC3, so handedness w has no CAST
# home and finish() refuses it unless the caller drops it explicitly). Carriage in
# this pipeline / in CAST is interchange preservation only: it is NOT native BO7
# engine or linker support, and no colour space, lightmap or layer-selector
# semantics are assumed -- values go through verbatim (linear interpolation only
# where finer() invents a midpoint vertex, exactly as it already did for UV0).


def _acc_float(mp, i):
    """accessor as float64, honouring glTF normalized integers (COLOR / TEXCOORD)"""
    a = mp.acc(i)
    if mp.j['accessors'][i].get('normalized') and np.issubdtype(a.dtype, np.integer):
        info = np.iinfo(a.dtype)
        return np.maximum(a.astype(np.float64) / info.max, -1.0) if info.min < 0 else a.astype(np.float64) / info.max
    return a.astype(np.float64)


def _check_extras(extras, n, what='vertices'):
    for k, v in (extras or {}).items():
        v = np.asarray(v)
        if k != 'vt' and not re.fullmatch(r'u[1-9]\d*|c\d+', k):
            raise C.BadInput('extra attribute %r has no documented CAST field; refusing silent loss' % k)
        want = 2 if k.startswith('u') else 4 if k.startswith('c') else None
        if v.ndim != 2 or len(v) != n or (want and v.shape[1] != want) or (k == 'vt' and v.shape[1] not in (3, 4)) or not np.isfinite(v).all():
            raise C.BadInput('extra attribute %s must be finite (%d, %s) for %s, got %s' % (k, n, want or '3 or 4', what, v.shape))
    return extras or {}


def _prim_extras(mp, a, n):
    """TEXCOORD_1.., COLOR_0.. and TANGENT of one primitive (batch6: these were dropped silently).
    Unknown per-vertex attributes refuse instead of vanishing."""
    extras = {}
    for name, i in sorted(a.items()):
        if name in ('POSITION', 'NORMAL', 'TEXCOORD_0'):
            continue
        m = re.fullmatch(r'(TEXCOORD|COLOR)_(\d+)', name)
        if m and m.group(1) == 'TEXCOORD':
            # same broken-number sanitisation UV0 already got (clip / NaN -> 0), no other change
            extras['u' + m.group(2)] = np.nan_to_num(np.clip(_acc_float(mp, i), -4096, 4096))
        elif m:
            c = _acc_float(mp, i)
            extras['c' + m.group(2)] = np.column_stack([c, np.ones(len(c))]) if c.shape[1] == 3 else c
        elif name == 'TANGENT':
            extras['vt'] = _acc_float(mp, i)
        else:
            raise C.BadInput('primitive attribute %r has no carriage in this converter; refusing silent loss' % name)
    for prefix, first in (('u', 1), ('c', 0)):                               # CAST ul/cl count contiguous layers; a gap cannot be written honestly
        idx = sorted(int(k[1:]) for k in extras if k[0] == prefix)
        if idx and idx != list(range(first, first + len(idx))):
            raise C.BadInput('%s layers must be contiguous from %s%d, got %s' % (prefix, prefix, first, idx))
    return _check_extras(extras, n, 'a primitive')


def _extras_at(extras, ids):
    return {k: np.asarray(v)[ids] for k, v in (extras or {}).items()}


def _concat_extras(parts, what):
    """extras of pieces about to share one vertex array. Different attribute sets
    refuse: inventing zeros for a piece that never had u1/c0 would be a fabrication."""
    keys = {tuple(sorted(p or {})) for p in parts}
    if len(keys) > 1:
        raise C.BadInput('%s: pieces carry different vertex attributes %s; refusing to drop or invent the difference' % (what, sorted(keys)))
    return {k: np.concatenate([p[k] for p in parts]) for k in (parts[0] if parts else {})}


def _surface(pos, nrm, uv, old, faces, own, extras):
    """a write_cast surface; the 6th extras element only when there is something to carry,
    so a map without extra attributes still produces the exact old 5-tuples"""
    s = (pos[old], nrm[old], uv[old], faces, own)
    return s + (_extras_at(extras, old),) if extras else s


def thin(v, n, uv, t, d, extras=None):
    """a prop with fewer triangles: corners in the same cube of d inches become one corner (same side and same part of the picture only).
    batch6: corners whose extra attributes differ at all never merge -- the first
    corner used to silently donate its u1/c0/vt to the others. Thinning is still
    the opt-in lossy geometry step it was; it just cannot substitute attributes."""
    k = np.column_stack([np.floor(v / d), np.round(n * 0.8), np.floor(uv * 4)]).astype(np.int64)
    if extras:
        rows = np.column_stack([np.asarray(extras[x], np.float64) for x in sorted(extras)])
        _u, inv = np.unique(rows, axis=0, return_inverse=True)
        k = np.column_stack([k, np.asarray(inv).reshape(-1).astype(np.int64)])
    _u, first, inv = np.unique(k, axis=0, return_index=True, return_inverse=True)
    t = first[np.asarray(inv).reshape(-1)][t]
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
    if len(t):
        t = t[np.unique(np.sort(t, axis=1), axis=0, return_index=True)[1]]
    return t


def prim(mp, q, d, M, cache, with_extras=False):
    """one primitive (positions, normals, uv, triangles) in its own space, props made simpler with detail d (0 = original).
    with_extras=True appends the extras dict (u1../c0../vt). The old 4-tuple call
    still works for a primitive that has no extra attributes, and refuses --
    rather than silently dropping them -- for one that has."""
    if q.get('mode', 4) != 4 or q.get('targets'):                           # batch6: points/lines/strips and morph targets used to be read as plain triangles / dropped
        raise C.BadInput('primitive mode %r / morph targets have no carriage here; refusing' % (q.get('mode', 4),))
    a = q['attributes']
    f = float(np.linalg.norm(M[:3, :3], axis=0).mean()) or 1.0                # size of this copy
    g = round(d / f * 4) / 4 if d else 0
    key = (tuple(sorted(a.items())), q['indices'], g)                        # batch6: POSITION+indices alone let a primitive with other normals/UVs/attributes reuse the first one's cache entry
    if key not in cache:
        v, n = mp.acc(a['POSITION']), mp.acc(a['NORMAL'])
        uv = _acc_float(mp, a['TEXCOORD_0']) if 'TEXCOORD_0' in a else np.zeros((len(v), 2))
        uv = np.nan_to_num(np.clip(uv, -4096, 4096))                       # a few BO3 props have broken numbers there
        extras = _prim_extras(mp, a, len(v))
        t = mp.acc(q['indices']).reshape(-1, 3).astype(np.int64)
        if g:
            t = thin(v, n, uv, t, g, extras) if np.ptp(v, axis=0).max() > 2 * g else t[:0]
        cache[key] = (v, n, uv, t, extras)
    v, n, uv, t, extras = cache[key]
    if with_extras:
        return v, n, uv, t, {k: x.copy() for k, x in extras.items()}        # collect() transforms tangents per node; the cache stays pristine
    if extras:
        raise C.BadInput('primitive carries %s; call prim(..., with_extras=True) -- the old 4-tuple would drop them silently' % sorted(extras))
    return v, n, uv, t


def cod_matrix(J, ni, parents):
    """the node's place in BO3 units, Z up. GrayWolf hangs every node under one root `cod_to_gltf` (0.0254, Y up). Box, origin, floors, doors, lights
    and the other steps (matrix()) are in BO3 units, so that root is left out; every other parent counts. With it (12-13, batch7) the
    rooms came out 39 times too small and lying on their side."""
    q = {k: v for k, v in parents.items() if J['nodes'][v].get('name') != 'cod_to_gltf'}
    return GT.world_matrix(J, ni, q)


HELPERS = ('global_invisible', 'invisible', 'invisible_decal', 'caulk')


def undrawn(m, name):
    """BO3 never shows these surfaces: its invisible material, caulk, shadow-only walls ('shadow') and puddle films whose only picture is a
    flat normal map. Built like the rest they came out as black pillars (Nacht, live 12-22) and teal walls (Kino 12-08, The Giant).
    -> why, or None. infinite_blackness stays: BO3 does draw it, as black"""
    m = m or {}
    if 'shadowcaster' in (m.get('techset') or ''):
        return 'shadow'
    if name in HELPERS or '$identitynormalmap' in str((m.get('albedo') or {}).get('path') or ''):
        return 'helper'
    return None


def collect(mp, lo, hi, skip, log, detail=0, solid_min=None):
    """-> {material: [[pos, nrm, uv, faces, area, node name, glTF material, extras]]}, only triangles with the middle in the box"""
    out, left, solid, cache, seen_gm = collections.defaultdict(list), collections.Counter(), {}, {}, {}
    parents = GT.parent_map(mp.j)   # batch7: hierarchy; the box, not the scene, still selects map pieces
    for ni, nd in enumerate(mp.j['nodes']):
        if 'mesh' not in nd:
            continue
        GT.check_rigid_node(nd, ni)   # skinned/morph/instanced map nodes refuse by name, never rigid-bound silently
        me, M = mp.j['meshes'][nd['mesh']], cod_matrix(mp.j, ni, parents)
        if nd.get('name', '').startswith('sky_') or me.get('name', '').startswith('skybox'):      # BO3's little sky ball at 0 0 0 is drawn far away there, here it would stand in the room
            left['sky'] += 1
            continue
        for q in me['primitives']:
            a = mp.j['accessors'][q['attributes']['POSITION']]
            c = np.array([[x, y, z] for x in (a['min'][0], a['max'][0]) for y in (a['min'][1], a['max'][1]) for z in (a['min'][2], a['max'][2])])
            c = c @ M[:3, :3].T + M[:3, 3]
            if (c.min(0) > hi).any() or (c.max(0) < lo).any():
                continue
            gm = mp.j['materials'][q['material']]
            name, al = gm['name'], (mp.mats.get(gm['name']) or {}).get('alpha')
            if seen_gm.setdefault(name, gm) != gm:                           # batch6: parts are keyed by name and material() takes the first part's gm -- two different glTF materials with one name used to cross-bind silently
                raise C.BadInput('two different glTF materials named %r; refusing an ambiguous binding' % name)
            if undrawn(mp.mats.get(name), name):
                left['BO3 never draws it'] += 1
                continue
            if al in ('cutout', 'auto') and name not in solid:
                solid[name] = holes(mp, mp.mats[name])[0]
            # UCE-1213: 0.45 dropped whole jungle/foliage layers (Shangri-La: 4 of 6 pieces were ALL see-through).
            # The floor is now a parameter: blend (real transparency) and decals stay out, but a cutout card with
            # even a little opaque area is geometry the player sees, so it is carried unless the caller says no.
            _floor = 0.45 if solid_min is None else float(solid_min)
            if solid.get(name, 1) < _floor or al == 'blend' or 'decal' in name or any(s in name or s in me['name'] for s in skip):
                left[al or 'skip'] += 1
                continue
            prop = not nd.get('name', '').startswith(('world', 'terrain', 'brushmodel'))
            v, n, uv, t, extras = prim(mp, q, detail if prop else 0, M, cache, with_extras=True)
            # batch7: one shared transform -- world positions, inverse-transpose normals (the
            # old inline n @ inv(A) was already that), tangent xyz by the linear part, AND what
            # was missing: a mirror (negative determinant) re-winds faces and flips tangent
            # handedness w. Singular linear parts refuse by name instead of a bare LinAlgError.
            v, n, t, vt = GT.transform_geometry(M, v.astype(float), n.astype(float), t, extras.get('vt'))
            k = v[t].mean(1)
            t = t[((k > lo) & (k < hi)).all(1)]
            if not len(t):
                continue
            n = n / (np.linalg.norm(n, axis=1)[:, None] + 1e-9)   # this pipeline's old normalisation, kept byte-for-byte
            if vt is not None:
                vt = vt.copy()
                vt[:, :3] = vt[:, :3] / (np.linalg.norm(vt[:, :3], axis=1)[:, None] + 1e-9)
                extras['vt'] = vt
            area = np.linalg.norm(np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]), axis=1).sum() / 2
            out[name].append([v, n, uv, t, area, me['name'], gm, extras])
    log('left out (see-through / decals / skipped): %s' % dict(left))
    return out


def near_spots(p, spots):
    """KINO-MATERIALS-008: True when any triangle centre of the piece is within a spot's radius ((x, y, z, r) in BO3 units)"""
    if not spots:
        return False
    k = p[0][p[3]].mean(1)
    return any((np.linalg.norm(k - np.array(s[:3], float), axis=1) < s[3]).any() for s in spots)


def budget(parts, tris, nmat, log, prio=None, has_picture=None):
    """the big surfaces first: pieces with the fewest triangles per area stay, until the budget is full.
    prio (opt-in, KINO-MATERIALS-008): list of (x, y, z, radius); pieces near a spot go first, and materials near a spot
    with a real colour picture rank first, without a picture last. Same tris / nmat limits. None = the old order."""
    allp = [(p[4] / len(p[3]), m, i) for m, l in parts.items() for i, p in enumerate(l)]
    if prio:
        nr = {(m, i): near_spots(p, prio) for m, l in parts.items() for i, p in enumerate(l)}
        allp = [(nr[m, i], d, m, i) for d, m, i in allp]
        allp.sort(reverse=True)
        allp = [(d, m, i) for _n, d, m, i in allp]
    else:
        allp.sort(reverse=True)
    used, keep = 0, collections.defaultdict(list)
    for d, m, i in allp:
        p = parts[m][i]
        if used + len(p[3]) <= tris:
            used += len(p[3])
            keep[m].append(p)
    big = sorted(keep, key=lambda m: -sum(p[4] for p in keep[m]))
    if prio:
        pic = has_picture or (lambda m: True)
        near = {m: any(near_spots(p, prio) for p in keep[m]) for m in keep}
        big.sort(key=lambda m: (not pic(m), not near[m]))                    # stable: inside each group still by area
        log('prio: %d of %d kept materials near the spots, %d without a picture' % (sum(near.values()), len(big), sum(not pic(m) for m in big)))
    for m in big[nmat:]:
        used -= sum(len(p[3]) for p in keep[m])
    log('%d tris of %d, %d materials of %d' % (used, sum(len(p[3]) for l in parts.values() for p in l), min(nmat, len(big)), len(parts)))
    return {m: keep[m] for m in big[:nmat]}


def has_picture(mp, name):
    """a real colour picture (not a $ placeholder, file present)"""
    gm = next((g for g in mp.j['materials'] if g['name'] == name), {})
    m = mp.mats.get(name) or {}
    if mp.img((m.get('albedo') or {}).get('path') or '-'):
        return True
    t = (gm.get('pbrMetallicRoughness') or {}).get('baseColorTexture')
    if not t:
        return False
    u = mp.j['images'][mp.j['textures'][t['index']]['source']].get('uri', '')
    return '%24' not in u and bool(mp.img(u))


def small(im, cap):
    w, h = im.size
    f = max(w, h) / cap
    return C._fit(im.resize((max(4, round(w / f)), max(4, round(h / f))), Image.LANCZOS) if f > 1 else im)


CH = {'r': 0, 'g': 1, 'b': 2, 'a': 3}


def tiled(path, size, scale, cap_min=8):
    """a picture repeated scale times over size (w, h), linear colours 0..1, RGBA"""
    sx, sy = max(1, round(scale[0])), max(1, round(scale[1]))
    w, h = max(cap_min, size[0] // sx), max(cap_min, size[1] // sy)
    a = np.asarray(Image.open(path).convert('RGBA').resize((w, h), Image.LANCZOS), np.float32) / 255
    if (w, h) != size:
        a = np.tile(a, (-(-size[1] // h), -(-size[0] // w), 1))[:size[1], :size[0]]
    return np.dstack([a[..., :3] ** 2.2, a[..., 3]])


FACTOR_FLAT = os.environ.get("BW_ROOM_FACTOR_FLAT", "0") == "1"     # KINO-TEX-003 (Claude 3): OPT-IN (review 015: default on would change existing Asylum/Moon/Tomb builds)


def factor_rgb(gm):
    """glTF baseColorFactor (linear) -> sRGB 0-255, None when absent or white (gamma 2.2 = estimate of the sRGB curve)"""
    f = (gm.get('pbrMetallicRoughness') or {}).get('baseColorFactor')
    if not f or len(f) < 3 or all(abs(c - 1.0) < 0.02 for c in f[:3]):
        return None
    return tuple(int(round(min(1.0, max(0.0, c)) ** (1 / 2.2) * 255)) for c in f[:3])


def fallback_colour(gm, on=None):
    """colour of a material without any picture: its factor colour when the flag is on, else the old grey"""
    fc = factor_rgb(gm) if (FACTOR_FLAT if on is None else on) else None
    return fc or (110, 105, 95)


def _factor_alpha(gm):
    f = (gm.get('pbrMetallicRoughness') or {}).get('baseColorFactor') or []
    return float(min(1.0, max(0.0, f[3]))) if len(f) > 3 else 1.0


def _bake_alpha(mp, m, base, layers, size, base_alpha=None):
    """alpha (0..1, size) for bake()'s picture, batch6. The source is the one
    holes() already defined -- alpha_map, else albedo, else the glTF base colour
    picture -- channel 3, verbatim apart from the resize bake() already did.
    No map alpha semantics are invented: the one code-documented exception
    (alpha 'auto' whose alpha channel is the colour-tint mask, holes()) stays
    opaque because that channel was consumed as a mask, not transparency;
    layered alpha with no designated source, and a declared cutout/auto/blend
    material with no alpha source at all, refuse instead of guessing a
    composite. Which of these a native BO7 material would honour is still the
    PC design job -- this only stops the converter destroying the channel."""
    q = (m.get('color_tint') or {}).get('mask') or {}
    if solid_shader(m) or m.get('alpha') == 'auto' and q.get('channel') == 'a' and not m.get('alpha_map'):
        return np.ones(size[::-1], np.float32)
    p = mp.img((m.get('alpha_map') or m.get('albedo') or {}).get('path') or '-') or base
    if p:
        if p == base and base_alpha is not None:
            return base_alpha
        return tiled(p, size, (1, 1))[..., 3]
    if layers:
        for l in layers:
            t = mp.img((l.get('albedo') or {}).get('path') or '-')
            if t:
                with Image.open(t) as im:
                    if im.convert('RGBA').getchannel('A').getextrema()[0] < 255:
                        raise C.BadInput('material %r: layered pictures carry alpha but no alpha_map/albedo designates it; '
                                         'layer alpha compositing is undecided (PC design), refusing to invent it' % m.get('name'))
    if m.get('alpha') in ('cutout', 'auto', 'blend'):
        raise C.BadInput('material %r is %s but has no alpha_map/albedo/base colour picture to take alpha from' % (m.get('name'), m.get('alpha')))
    return np.ones(size[::-1], np.float32)


def _bake_inputs(mp, m, gm, cap):
    """Resolve and size the pictures from their headers. Planning the light budget needs no pixel data."""
    pb = gm.get('pbrMetallicRoughness', {})
    for _k, _t in (('baseColorTexture', pb.get('baseColorTexture')), ('normalTexture', gm.get('normalTexture')),
                   ('emissiveTexture', gm.get('emissiveTexture')), ('occlusionTexture', gm.get('occlusionTexture'))):
        if isinstance(_t, dict) and (_t.get('texCoord', 0) or _t.get('extensions')):   # batch6: the baked picture is sampled with UV0; a UV1 / transformed binding must not be rebound to UV0 silently
            raise C.BadInput('material %r: %s uses texCoord %r / a texture transform; multi-UV material binding is undecided (PC design)' % (gm.get('name'), _k, _t.get('texCoord', 0)))
    base = mp.img((m.get('albedo') or {}).get('path') or '-')
    if not base and 'baseColorTexture' in pb:
        tx = mp.j['textures'][pb['baseColorTexture']['index']]                 # Ghosts exports name the picture in an extension (MSFT_texture_dds), not in 'source'
        no = tx.get('source', next((x['source'] for x in (tx.get('extensions') or {}).values() if isinstance(x, dict) and 'source' in x), None))
        base = mp.img(mp.j['images'][no].get('uri') or '-') if no is not None else None
    layers = m.get('layers') or []
    masks = [mp.img(l['mask']['path']) for l in layers if l.get('mask')]
    ref = next((x for x in masks if x), None) or mp.img((m.get('normal') or {}).get('path') or '-') if layers else base
    ref = ref or base
    if not ref:
        return base, layers, None
    with Image.open(ref) as im:
        w, h = im.size
    c = cap * 2 if layers else cap
    f = max(1, max(w, h) / c)
    size = (C._pow2_floor(max(4, int(w / f))), C._pow2_floor(max(4, int(h / f))))
    return base, layers, size


def bake(mp, m, gm, cap):
    """BO3 layers to one sRGB colour picture. Specular/emissive add colour only, alpha comes from _bake_alpha."""
    base, layers, size = _bake_inputs(mp, m, gm, cap)
    if not size:
        return None
    pb = gm.get('pbrMetallicRoughness', {})
    flat = np.ones((size[1], size[0], 4), np.float32) * 0.2
    flat[..., 3] = 1
    factor_a = 1.0
    if not layers:
        out = (tiled(base, size, (1, 1)) if base else flat)
        ct = m.get('color_tint')
        rgb = out[..., :3]
        if ct:
            k, q = np.array(ct['color'][:3], np.float32), ct.get('mask') or {}
            mp_ = mp.img(q.get('path') or '-')
            mk = np.asarray(Image.open(mp_).convert('RGBA').resize(size), np.float32)[..., CH.get(q.get('channel', 'a'), 3)] / 255 if mp_ else np.ones(size[::-1], np.float32)
            rgb = rgb * (1 - mk[..., None]) + rgb * k * mk[..., None]
        else:
            rgb = rgb * np.array(pb.get('baseColorFactor', [1, 1, 1, 1])[:3], np.float32)
            factor_a = _factor_alpha(gm)                                     # glTF: baseColorFactor[3] multiplies alpha (only where the factor colour is applied at all)
    else:
        rgb = None
        for l in layers:
            t = mp.img((l.get('albedo') or {}).get('path') or '-')
            sp2 = mp.img(next((x['path'] for x in m.get('sources', []) if x['semantic'] == '0x4ED66430'), '-'))
            if rgb is not None and sp2 and t and 'black_color' in t:          # second layer = metal: BO3 keeps its colour in the specular picture
                q = np.array(l.get('tint', [1, 1, 1])[:3], np.float32)         # its tint is dark but has the colour of the metal (gold, copper)
                t, l = sp2, dict(l, tint=list(0.8 * q / max(q.max(), 1e-4)))
            col = (tiled(t, size, l.get('uv_scale', (1, 1))) if t else flat)[..., :3] * np.array(l.get('tint', [1, 1, 1])[:3], np.float32)
            q = l.get('mask') or {}
            mk = mp.img(q.get('path') or '-')
            if rgb is None:
                rgb = col
            elif mk:
                with Image.open(mk) as im:
                    g = np.asarray(im.convert('RGBA').resize(size, Image.LANCZOS), np.float32)[..., CH.get(q.get('channel', 'r'), 0)] / 255
                if q.get('invert'):
                    g = 1 - g
                rgb = rgb * (1 - g[..., None]) + col * g[..., None]
    sp = m.get('specular') or {}
    k = np.array((sp.get('tint') or ([1.0] if sp.get('path') and '$' not in sp['path'] else [0.04]))[:3], np.float32)     # no tint = the picture as it is (weapons)
    if k.max() > 0.08 and mp.img(sp.get('path') or '-'):                      # metal: colour is in the specular map, BO7 wants one colour
        rgb = rgb + 0.8 * tiled(mp.img(sp['path']), size, (1, 1))[..., :3] * k
    em = m.get('emissive') or {}
    if mp.img(em.get('path') or '-') and '$' not in em['path']:                # what glows in BO3 gets its glow colour here (our BO7 material has no light of its own)
        rgb = rgb + 0.8 * tiled(mp.img(em['path']), size, (1, 1))[..., :3] * np.array((em.get('color') or [1, 1, 1])[:3], np.float32).clip(0, 1) ** (1 / 2.2)
    alpha = _bake_alpha(mp, m, base, layers, size, out[..., 3] if not layers and base else None)
    a = np.rint(np.clip(alpha * factor_a, 0, 1) * 255).astype(np.uint8)
    return Image.fromarray(np.dstack([(np.clip(rgb, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8), a]))


def glow_picture(col, light, cap=256):
    """colour picture x light (r, g, b; 1 = as bright as in the picture) = what the wall shines by itself"""
    im = small(col.convert('RGB'), cap)
    a = (np.asarray(im, np.float32) / 255) ** 2.2 * np.array(light, np.float32)
    out = Image.fromarray((np.clip(a, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)).convert('RGBA')
    out.putalpha(col.convert('RGBA').getchannel('A').resize(im.size, Image.LANCZOS))   # batch6: the light picture keeps the colour picture's alpha
    return out


def light_sizes(groups, total=230e6, least=64):
    """the linker keeps its own copy of every picture for every light, and one zone takes only so much. The light picture is what the eye sees, so it stays sharp on the big walls;
    colour and surface (only for BO7's own lamps) are half as big. groups = {key: (area, (w, h))} -> {key: longest side of the light picture}"""
    cap = {k: max(wh) for k, (_a, wh) in groups.items()}
    px = {k: 1.5 * wh[0] * wh[1] for k, (_a, wh) in groups.items()}
    left = total - sum(px.values())
    order = sorted(groups, key=lambda k: groups[k][0] / px[k])
    while left < 0:
        n = 0
        for k in order:
            if left >= 0:
                break
            if cap[k] > least:
                left += px[k] * 3 / 4
                px[k] /= 4; cap[k] //= 2; n += 1
        if not n:
            break
    return cap


def half(row, ref, cap, done):
    """the four pictures of a material, not bigger than cap (made once)"""
    def one(p):
        if (p, cap) not in done:
            with Image.open(p) as im:
                if max(im.size) <= cap:
                    done[p, cap] = p
                else:
                    q = done[p, cap] = '%s_%d.png' % (p[:-4], cap)
                    small(im.copy(), cap).save(q, compress_level=1)
        return done[p, cap]
    return {k: {**v, 'path': one(v['path'])} if isinstance(v, dict) and 'path' in v and k != 'emissive' else v for k, v in row.items()}, {k: v if k == 'emissive' else one(v) for k, v in ref.items()}   # batch6: emissive is the sharp light picture in the refs too, not only in the row


def own_size(p, size, cap):
    """The normal and gloss pictures follow the size of the colour picture. BO3 gives many surfaces a one-colour stand-in of 8x8 as colour and keeps
    the pattern in the normal (The Giant's hexagon floor): those keep their own size, else the pattern is gone. -> (w, h)"""
    if max(size) > 32:
        return size
    with Image.open(p) as im:
        w, h = im.size
    k = max(1, max(w, h) / cap)
    return tuple(max(a, C._pow2_floor(max(4, int(b / k)))) for a, b in zip(size, (w, h)))


def same_size(paths):
    """bo7-linker refuses a material whose colour and normal differ in size (12-22, Station's wall guns: colour 8x8, normal 512x512).
    The smaller pictures are made as big as the biggest, so the pattern in the normal stays"""
    size = []
    for p in paths:
        with Image.open(p) as im:
            size.append(im.size)
    big = max(w for w, _h in size), max(h for _w, h in size)
    for p, s in zip(paths, size):
        if s != big:
            with Image.open(p) as im:
                n = im.resize(big, Image.BILINEAR)
            n.save(p)


def material(mp, gm, own, tex, cap, bright=1.0, sharp=False, light=None, share=None, glow=None, cache=None):
    m = mp.mats.get(gm['name']) or {}
    ident = (gm, m, cap, bright, sharp, tex)                                 # everything baked into the shared pictures
    if cache is not None and share in cache:                                 # same wall, another light: only the light picture is new
        row, ref, _n, col, was = cache[share]
        if was != ident:                                                     # batch6: a share key alone used to rebind a different material / cap / brightness to the first pictures
            raise C.BadInput('material cache key %r reused for different material settings; refusing a silent rebinding' % (share,))
        row, ref = half(row, ref, max(64, (glow or 1024) // 2), cache.setdefault('', {}))
        e = os.path.join(tex, own + '_emi.png')
        glow_picture(col, light, glow or max(col.size)).save(e, compress_level=1)
        return {**row, 'name': own, 'emissive': {'path': e}}, {**ref, 'emissive': e}, None   # batch6: refs pointed at the previous light's emissive (or none)
    col = bake(mp, m, gm, cap)
    note = None if col else gm['name'] + ': no colour picture, grey'
    if col is None:                                                          # KINO-TEX-003: opt-in factor colour (BW_ROOM_FACTOR_FLAT=1), default the old grey
        fc = fallback_colour(gm)
        col = Image.new('RGBA', (64, 64), tuple(fc) + (int(round(_factor_alpha(gm) * 255)),))   # batch6: factor alpha is not dropped with the missing picture
        if fc != (110, 105, 95):
            note = gm['name'] + ': no colour picture, base colour %s' % (fc,)
    col = col.convert('RGBA')
    solid, hole = holes(mp, m)
    if hole is not None and 0 < solid < 1 and os.environ.get('BW_MAP_HOLE_FILL', '0') == '1':
        # batch6: OPT-IN ONLY. This used to run silently on every cutout/auto
        # material -- the holes were painted over with the average solid colour
        # and the picture saved opaque, so a transparent material arrived solid
        # with nothing said. Now the default keeps colour and alpha as baked;
        # the old edge fill is an explicit caller decision, fills RGB only,
        # keeps alpha, and says so in the note.
        k = np.asarray(Image.fromarray((hole * 255).astype(np.uint8)).resize(col.size, Image.BILINEAR), float)[..., None] / 255
        a = np.asarray(col, float)
        a[..., :3] = a[..., :3] * k + (a[..., :3] * k).sum((0, 1)) / max(1, k.sum()) * (1 - k)
        col = Image.fromarray(a.astype(np.uint8))
        note = ((note + '; ') if note else '') + gm['name'] + ': hole RGB filled (BW_MAP_HOLE_FILL=1), alpha kept'
    if sharp:                                                                # the HD version: same picture, clearer edges (colour only -- unsharp on alpha rings the cutout edge)
        a = col.getchannel('A')
        col = col.convert('RGB').filter(ImageFilter.UnsharpMask(1.6, 80, 2)).convert('RGBA')
        col.putalpha(a)
    if bright != 1:
        a = np.asarray(col, float)
        a[..., :3] = np.clip(a[..., :3] * bright, 0, 255)                    # batch6: brightness used to scale alpha too
        col = Image.fromarray(a.astype(np.uint8))
    f = {x: os.path.join(tex, (share or own) + s) for x, s in (('a', '_col.png'), ('n', '_nrm.png'), ('g', '_gls.png'), ('o', '_occ.png'))}
    col.convert('RGBA').save(f['a'])
    q = mp.img((m.get('normal') or {}).get('path') or '-')
    fine = lambda p: own_size(p, col.size, cap)
    (C._rgba(q, fine(q)) if q else Image.new('RGBA', col.size, (128, 128, 255, 255))).save(f['n'])
    ro = m.get('roughness') if isinstance(m.get('roughness'), dict) else {}
    r = mp.img(ro.get('path') or '-')
    (C._rgba(r, fine(r)) if r else Image.new('RGBA', col.size, (int(255 * (1 - m.get('roughness_value', 0.7))),) * 3 + (255,))).save(f['g'])
    o = mp.img((m.get('occlusion') or {}).get('path') or '-')
    (C._rgba(o, col.size) if o else Image.new('RGBA', col.size, (255, 255, 255, 255))).save(f['o'])
    same_size([f[x] for x in 'ango'])
    row = {}
    if light is not None:                                                    # light of its own (the linker's emissive map)
        e = os.path.join(tex, own + '_emi.png')
        glow_picture(col, light, glow or max(col.size)).save(e, compress_level=1)
        row = {'emissive': {'path': e}}
    alpha_val, techset_val, src_meta = C.resolve_material_props(m if isinstance(m, dict) else None)
    mat_row = {**row, 'name': own, 'alpha': alpha_val, 'techset': techset_val, 'albedo': {'path': f['a']}, 'normal': {'path': f['n'], 'encoding': 'xy'},
               'roughness': {'path': f['g'], 'channel': ro.get('channel', 'r') if r else 'r', 'invert': bool(ro.get('invert', True)) if r else True},
               'occlusion': {'path': f['o'], 'channel': 'r'}}
    if src_meta is not None:
        mat_row['source_material_meta'] = src_meta
    refs = {'albedo': f['a'], 'normal': f['n'], 'roughness': f['g']}        # documented CAST slots, this material's own files (occlusion stays row-only: mapping it to CAST 'ao' is not assumed)
    if light is not None:
        refs['emissive'] = e
    out = (mat_row, refs, note)
    if cache is not None:
        cache[share] = (*out, col, ident)
        row, ref = half(out[0], out[1], max(64, (glow or 1024) // 2), cache.setdefault('', {}))
        return row, ref, note
    return out


def picture_threads():
    """how many materials get their pictures at once (BW_MAP_PICTURE_THREADS=1 = one after the other). Pillow and numpy let go of Python while they work"""
    try:
        n = int(os.environ.get('BW_MAP_PICTURE_THREADS', '0'))
    except ValueError:
        n = 0
    return min(n, 16) if n > 0 else max(1, min(4, (os.cpu_count() or 4) // 4))


def pictures(pool, jobs):
    """jobs = [(share key or None, own name, args of material() before the cache)] -> {own: how to get what material() gives}.
    One wall in several lights shares its pictures, so its lights stay together and in order; different walls do not touch each other's files."""
    walls = collections.OrderedDict()
    for share, own, args in jobs:
        walls.setdefault(own if share is None else (share.lower(),), []).append((own, args))

    def wall(todo, shared):
        cache, got = {} if shared else None, {}
        for own, args in todo:
            try:
                got[own] = material(*args, cache), None
            except Exception as e:                                           # told when its turn comes, as before
                got[own] = None, e
                break
        return got
    out = {}
    for k, todo in walls.items():
        f = pool.submit(wall, todo, isinstance(k, tuple))
        for own, _a in todo:
            out[own] = f
    return out


def finer(pos, nrm, uv, t, size, rounds=4, extras=None):
    """long edges get a corner in the middle (the same for both neighbours: no gaps), so every piece can have its own light.
    batch6: with extras, a midpoint gets the linear mean of its two ends for
    u1../c0.. (the interpolation finer already did for position and UV0) and a
    renormalised tangent; tangent handedness must agree at both ends, because
    a midpoint on a handedness seam has no honest w. extras=None keeps the
    exact old 4-tuple."""
    if extras is not None:
        extras = {k: np.asarray(v, np.float64).copy() for k, v in _check_extras(extras, len(pos)).items()}
    for _ in range(rounds):
        e = np.sort(np.stack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]], 1), axis=2)
        ln = np.linalg.norm(pos[e[..., 0]] - pos[e[..., 1]], axis=2) > size
        if not ln.any():
            break
        u, inv = np.unique(e[ln], axis=0, return_inverse=True)
        mid = np.full(e.shape[:2], -1, np.int64)
        mid[ln] = len(pos) + np.asarray(inv).reshape(-1)
        n = nrm[u].mean(1)
        if extras is not None:
            for k, v in extras.items():
                mid_v = v[u].mean(1)
                if k == 'vt':
                    if v.shape[1] == 4 and not (v[u[:, 0], 3] == v[u[:, 1], 3]).all():
                        raise C.BadInput('finer: a long edge joins opposite tangent handedness; a midpoint w would be invented')
                    mid_v[:, :3] = mid_v[:, :3] / (np.linalg.norm(mid_v[:, :3], axis=1)[:, None] + 1e-9)
                extras[k] = np.concatenate([v, mid_v])
        pos, uv = np.concatenate([pos, pos[u].mean(1)]), np.concatenate([uv, uv[u].mean(1)])
        nrm = np.concatenate([nrm, n / (np.linalg.norm(n, axis=1)[:, None] + 1e-9)])
        k, out = ln.sum(1), [t[~ln.any(1)]]
        a, m = t[k == 3], mid[k == 3]
        out += [np.column_stack([a[:, 0], m[:, 0], m[:, 2]]), np.column_stack([m[:, 0], a[:, 1], m[:, 1]]), np.column_stack([m[:, 2], m[:, 1], a[:, 2]]), m]
        for s in range(3):                                                   # turned so that the first edge is the long one / the third the short one
            r = [s, (s + 1) % 3, (s + 2) % 3]
            q = (k == 1) & ln[:, s]
            a, m = t[q][:, r], mid[q, s]
            out += [np.column_stack([a[:, 0], m, a[:, 2]]), np.column_stack([m, a[:, 1], a[:, 2]])]
            q = (k == 2) & ~ln[:, r[2]]
            a, m, n2 = t[q][:, r], mid[q, r[0]], mid[q, r[1]]
            out += [np.column_stack([m, a[:, 1], n2]), np.column_stack([a[:, 0], m, n2]), np.column_stack([a[:, 0], n2, a[:, 2]])]
        t = np.concatenate(out)
    return (pos, nrm, uv, t) if extras is None else (pos, nrm, uv, t, extras)


def smooth_light(q, n, w, e, rounds):
    """the light rays make grain from face to face: faces that meet on the same wall share their light"""
    k = np.column_stack([np.round(q.reshape(-1, 3) * 2), np.repeat(np.round(n * 1.6), 3, axis=0)]).astype(np.int32)
    # Only equality matters. Sort whole fixed-width keys instead of comparing six structured fields.
    _u, inv = np.unique(np.ascontiguousarray(k).view(np.dtype((np.void, k.shape[1] * k.itemsize))), return_inverse=True)
    inv = np.asarray(inv).reshape(-1)
    a = np.repeat(np.sqrt(w) + 1e-3, 3)
    tot = np.bincount(inv, a)
    x = np.log(e + 1e-3)
    for _ in range(rounds):
        v = np.column_stack([np.bincount(inv, a * np.repeat(x[:, i], 3)) / tot for i in range(3)])
        x = .3 * x + .7 * v[inv].reshape(-1, 3, 3).mean(1)
    return np.maximum(np.exp(x) - 1e-3, 0)


def light_groups(x, w, c, most, small_part=0.03):
    """every face -> one of the light colours c, at most `most` per material and none that is hardly used"""
    from bo3_map_light import near
    k = near(x, c)
    a = np.bincount(k, w, len(c))
    use = [j for j in np.argsort(-a)[:most] if a[j] > small_part * w.sum()] or [int(a.argmax())]
    return np.array(use)[near(x, c[use])]


def solid_shader(m):
    """alpha 'auto' = GrayWolf does not know. BO3's plain lit_emissive (mc/, mcs/) has see-through sisters of its own (.._transparent, .._decal), so in
    the plain one the picture's fourth channel is no hole. STATION-1222: ten consoles (console_1, 1502 triangles each) were left out for it and
    only their collision stood in the room."""
    return m.get('alpha') == 'auto' and not m.get('alpha_map') and re.fullmatch(r',?mcs?/lit_emissive(_plus)?', str(m.get('techset') or '').split('#')[0]) is not None


def holes(mp, m):
    """BO7 gets solid materials only. -> part of the picture that is solid (1.0 = no holes), mask"""
    q = (m.get('color_tint') or {}).get('mask') or {}
    if solid_shader(m) or m.get('alpha') not in ('cutout', 'auto') or (m['alpha'] == 'auto' and q.get('channel') == 'a'):     # there the alpha is a colour mask
        return 1.0, None
    p = mp.img((m.get('alpha_map') or m.get('albedo') or {}).get('path') or '-')
    if not p:
        return 1.0, None
    with Image.open(p) as im:
        a = np.asarray(im.convert('RGBA'))[..., 3] > 255 * m.get('alpha_cutoff', 0.5)
    return float(a.mean()), a


def weld(pos, nrm, uv, t, extras=None):
    """UVs near 0 (whole tiles taken off per triangle) and every vertex once.
    batch6: extras follow the exact vertex ids weld keeps or duplicates -- weld
    never merged two different vertices, it only reordered them and (for the
    tile shift) duplicated one vertex per shift, which is why carriage here is
    exact. Only UV0 is tile-shifted: u1.. tiling is not assumed. extras=None
    keeps the exact old 4-tuple."""
    if extras is not None:
        _check_extras(extras, len(pos))
    if len(t) and np.abs(uv[np.unique(t)]).max() > 4:
        c = t.reshape(-1)
        sh = np.repeat(np.floor(uv[t].min(1)), 3, axis=0)
        key, inv = np.unique(np.column_stack([c, sh.astype(np.int64)]), axis=0, return_inverse=True)
        o = key[:, 0]
        out = (pos[o], nrm[o], uv[o] - key[:, 1:], np.asarray(inv).reshape(-1, 3))
        return out if extras is None else out + (_extras_at(extras, o),)
    u, inv = np.unique(t, return_inverse=True)
    out = (pos[u], nrm[u], uv[u], np.asarray(inv).reshape(-1, 3))
    return out if extras is None else out + (_extras_at(extras, u),)


_SHA = {}


def file_sha(p):
    """sha256 of a file; asked again only when its size or time changed"""
    st = os.stat(p)
    k = (os.path.abspath(p), st.st_size, st.st_mtime_ns)
    if k not in _SHA:
        with open(p, 'rb') as f:
            _SHA[k] = hashlib.file_digest(f, 'sha256').hexdigest()
    return _SHA[k]


def light_key(glb, lo, hi, baked):
    """everything the kept light of a piece was made from: the map file (lamps, walls) and its materials, the box, the rays, the sky by its content.
    gain, sky_gain and lift are not in it: they are put on the kept light afterwards, so another strength needs no new light"""
    src = baked.get('light_glb') or glb
    mats = os.path.splitext(src)[0] + '.materials.json'
    sky = baked.get('sky', (.55, .62, .75))
    sky = [float(x) for x in sky] if len(sky) == 3 else [file_sha(sky[0]), float(sky[1])]
    what = ['light 1', file_sha(src), file_sha(mats) if os.path.isfile(mats) else None, [float(x) for x in lo], [float(x) for x in hi], int(baked.get('rays', 48)), sky]
    return hashlib.sha256(json.dumps(what).encode()).hexdigest()


def kept_light(keep, key):
    """the light in the file, or None when it is missing, broken, or was made from something else (files from before 2026-12-27 do not say from what)"""
    try:
        with np.load(keep, allow_pickle=False) as z:
            return (z['at'], z['e']) if 'key' in z.files and str(z['key']) == key else None
    except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile):
        return None


def build(glb, folder, lo, hi, origin, out, tris=350000, nmat=120, cap=512, surfs_per_model=40, tris_per_model=60000, skip=(), shown=None, bright=1.0, maps=(), detail=0, sharp=False, light=None, baked=None, log=print, prio=None, chunk=0, chunk_from=0, solid_min=None):
    C.check_folder_name(folder)
    mp = Map(glb)
    origin = np.array(origin, float)
    if prio:
        parts = budget(collect(mp, np.array(lo, float), np.array(hi, float), skip, log, detail, solid_min), tris, nmat, log, prio, lambda m: has_picture(mp, m))
    else:
        parts = budget(collect(mp, np.array(lo, float), np.array(hi, float), skip, log, detail, solid_min), tris, nmat, log)
    work = os.path.join(out, '_work_' + folder)
    shutil.rmtree(work, ignore_errors=True)
    tex = os.path.join(work, 'textures')
    os.makedirs(tex)
    rows, refs, notes, S, seen = [], {}, [], [], {}
    if baked:                                                                # {'rays', 'sky', 'gain', 'size', 'colors', 'most', 'tone'}: the light of the BO3 map itself
        from bo3_map_light import Light, lift
        li = Light(baked.get('light_glb') or glb, lo, hi, baked.get('rays', 48), baked.get('sky', (.55, .62, .75)), log=log, later=True)
        G, E, W = {}, [], []
        for m, l in parts.items():
            P, N, U, T, X, o = [], [], [], [], [], 0
            for q in l:
                v, n, uv, t, x = finer(q[0], q[1], q[2], q[3], baked.get('size', 72), extras=q[7] if len(q) > 7 else {})
                P.append(v); N.append(n); U.append(uv); T.append(t + o); X.append(x); o += len(v)
            P, N, U, T = np.concatenate(P), np.concatenate(N), np.concatenate(U), np.concatenate(T)
            G[m] = (P, N, U, T, _concat_extras(X, 'material %r' % m))
            q = P[T]
            n = N[T].mean(1)
            g = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0])
            W.append(np.linalg.norm(g, axis=1) / 2)
            E.append((q.mean(1), n / (np.linalg.norm(n, axis=1)[:, None] + 1e-9)))
        cut = np.cumsum([len(w) for w in W])[:-1]
        w = np.concatenate(W)
        keep = os.path.join(out, '_light', folder + '.npz')                  # the slow part is kept: another strength later does not need it again
        at = np.concatenate([q[0] for q in E])
        key = light_key(glb, lo, hi, baked)
        e = kept_light(keep, key) if baked.get('keep', True) else None
        if e is not None and e[0].shape == at.shape and len(e[1]) == len(at) and np.allclose(e[0], at, atol=.01):
            e = e[1]
            log('light taken from ' + keep)
        else:
            if os.path.isfile(keep):
                log('the kept light was made from another sky, map or setting: made again')
            li.prepare()
            e = li.at(at, np.concatenate([q[1] for q in E]), split=True)
            os.makedirs(os.path.dirname(keep), exist_ok=True)
            np.savez_compressed(keep, at=at.astype('f4'), e=e.astype('f4'), key=key)
        if baked.get('only'):
            return keep
        e = e[:, :3] + e[:, 3:] * baked.get('sky_gain', 1.0)
        log('%d faces after splitting, light middle/80/99%%: %s' % (len(w), np.percentile(e.max(1), [50, 80, 99]).round(3)))
        e = smooth_light(np.concatenate([G[m][0][G[m][3]] for m in parts]), np.concatenate([q[1] for q in E]), w, e, baked.get('smooth', 4)) * baked.get('gain', 1.0)
        e = lift(e, baked.get('lift', 1.0))
        e = e / (1 + e.max(1)[:, None])                                      # very bright places get flatter, the colour stays
        x = li.space(e)
        pal = li.palette(e, w, baked.get('colors', 32))
        shine = li.color(pal)
        new = {}
        for m, xm, wm in zip(parts, np.split(x, cut), np.split(w, cut)):
            P, N, U, T, X = G[m]
            k = light_groups(xm, wm, pal, 1 + min(baked.get('most', 12) - 1, int(wm.sum() / 9000)))
            for j in np.unique(k):
                new[m, int(j)] = [[P, N, U, T[k == j], float(wm[k == j].sum()), '', parts[m][0][6], X]]
        log('%d materials with %d lights of their own' % (len(parts), len(new)))
        parts = new
        wh = {}
        for (m, _), group in new.items():
            if m not in wh:
                wh[m] = _bake_inputs(mp, mp.mats.get(m) or {}, group[0][6], cap)[2] or (64, 64)
        glow = light_sizes({k: (l[0][4], wh[k[0]]) for k, l in new.items()}, baked.get('pixels', 230e6))
        log('light pictures: %s' % dict(collections.Counter(glow.values())))
    pend, jobs = [], []
    for m, l in parts.items():
        lit, gl = light, None
        if baked:
            gl = glow[m]
            m, j = m
            lit, own = shine[j], C.material_name(folder, '%s_%02d' % (m, j))
        else:
            own = C.material_name(folder, m)
        if own in seen:
            raise C.BadInput('two materials get the same name: %s / %s' % (m, seen[own]))
        seen[own] = m
        share = m if baked else None
        jobs.append((share, own, (mp, l[0][6], own, tex, cap, bright, sharp, lit, share, gl)))
    pool = ThreadPoolExecutor(picture_threads())
    try:
        made = pictures(pool, jobs)
        for (m, l), (_share, own, _args) in zip(parts.items(), jobs):
            m = m[0] if baked else m
            got, wrong = made[own].result()[own]
            if wrong is not None:
                raise wrong
            row, refs[own], note = got
            rows.append(row)
            notes += [note] if note else []
            P, N, U, T, X, o = [], [], [], [], [], 0
            for q in l:
                v, n, uv, t, x = weld(q[0] - origin, q[1], q[2], q[3], q[7] if len(q) > 7 else {})
                P.append(v); N.append(n); U.append(uv); T.append(t + o); X.append(x)
                o += len(v)
            P, N, U, T = np.concatenate(P).astype('f4'), np.concatenate(N).astype('f4'), np.concatenate(U).astype('f4'), np.concatenate(T)
            X = {k: v.astype('f4') for k, v in _concat_extras(X, 'material %r' % m).items()}
            if chunk:                                                            # KINO-PERF-149b: cut per grid cell later (all materials first)
                pend.append((m, own, P, N, U, T, X))
                continue
            N, T, fixed, dropped = fix_normals(P, N, T)
            if fixed or dropped:
                log('normals %s: %d repaired, %d degenerate triangles dropped' % (own, fixed, dropped))
            T, _n = C.orient_faces(P, N, T)
            T = T[np.lexsort(np.floor(P[T].mean(1) / 200).T)]                  # neighbours together: each surface is one place
            for old, f in C.split_surface(len(P), T):
                S.append(_surface(P, N, U, old, f, own, X))
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    if chunk:
        S, keys = chunk_surfaces(pend, origin, chunk, chunk_from, log)
        return finish(S, rows, refs, notes, work, out, folder, glb, shown, maps, surfs_per_model, tris_per_model, log, keys=keys)
    return finish(S, rows, refs, notes, work, out, folder, glb, shown, maps, surfs_per_model, tris_per_model, log)


NORMAL_MIN = 1e-3                                                         # KINO-NORMALS-058: below this length the linker says BO7_NORMAL_INVALID


def fix_normals(P, N, T):
    """KINO-NORMALS-058 (Claude 3): vertex normals of (near) zero length -> the area-weighted normal of their faces.
    Only a degenerate triangle (zero area) that leaves such a vertex without a normal is dropped. Untouched when every
    normal is fine (so earlier builds stay byte-identical). -> (N, T, repaired, dropped)"""
    ln = np.linalg.norm(N.astype(np.float64), axis=1)
    bad = ln < NORMAL_MIN
    if not bad.any():
        return N, T, 0, 0
    p = P.astype(np.float64)
    fn = np.cross(p[T[:, 1]] - p[T[:, 0]], p[T[:, 2]] - p[T[:, 0]])
    acc = np.zeros((len(P), 3))
    for k in range(3):
        np.add.at(acc, T[:, k], fn)
    al = np.linalg.norm(acc, axis=1)
    ok = bad & (al > 1e-12)
    N = N.copy()
    N[ok] = (acc[ok] / al[ok][:, None]).astype(N.dtype)
    still = bad & ~ok                                                        # only degenerate faces touch these vertices
    drop = still[T].any(1)
    return N, T[~drop], int(ok.sum()), int(drop.sum())


WHOLE = 'whole'


def cell_keys(cen, chunk):
    """map-space face centres -> grid key 'x_y' (grid anchored at map 0,0, 2D)"""
    c = np.floor(cen[:, :2] / chunk).astype(np.int64)
    return np.array(['%d_%d' % (a, b) for a, b in c])


def fold_keys(tris, small=3000):
    """keys with fewer than `small` tris join the 8-neighbour key with the most tris (repeated until stable) -> {key: target}"""
    tris = dict(tris)
    to = {k: k for k in tris}
    for k in sorted(tris, key=lambda k: tris[k]):
        if k == WHOLE or k not in tris or tris[k] >= small:
            continue
        x, y = map(int, k.split('_'))
        nb = ['%d_%d' % (x + a, y + b) for a in (-1, 0, 1) for b in (-1, 0, 1) if (a or b)]
        nb = [q for q in nb if q in tris]
        if not nb:
            continue
        t = max(nb, key=lambda q: (tris[q], q))
        tris[t] += tris.pop(k)
        for q, v in to.items():
            if v == k:
                to[q] = t
    return to


def chunk_surfaces(pend, origin, chunk, chunk_from, log=print):
    """KINO-PERF-149b (Claude 3): cut every material into grid cells after light grouping (the per-face light is unchanged)
    -> (S, key per surface). Materials with fewer than chunk_from faces (all light groups together) stay 'whole'."""
    total = collections.Counter()
    for m, own, P, N, U, T, *_x in pend:
        total[m] += len(T)
    fk, tris = [], collections.Counter()
    for m, own, P, N, U, T, *_x in pend:
        k = cell_keys(P[T].mean(1).astype(np.float64) + origin, chunk) if total[m] >= chunk_from else np.full(len(T), WHOLE)
        fk.append(k)
        for q, c in zip(*np.unique(k, return_counts=True)):
            tris[q] += int(c)
    to = fold_keys(tris)
    S, keys, rep = [], [], collections.Counter()
    for q, k in zip(pend, fk):
        m, own, P, N, U, T = q[:6]
        X = q[6] if len(q) > 6 else {}
        k = np.array([to[q] for q in k])
        for q in sorted(set(k)):
            t = T[k == q]
            u, inv = np.unique(t, return_inverse=True)
            p, n, uv, t, x = P[u], N[u], U[u], np.asarray(inv).reshape(-1, 3), _extras_at(X, u)
            n, t, fixed, dropped = fix_normals(p, n, t)
            if fixed or dropped:
                log('normals %s %s: %d repaired, %d degenerate triangles dropped' % (own, q, fixed, dropped))
            t, _n = C.orient_faces(p, n, t)
            t = t[np.lexsort(np.floor(p[t].mean(1) / 200).T)]
            for old, f in C.split_surface(len(p), t):
                S.append(_surface(p, n, uv, old, f, own, x)); keys.append(q); rep[q] += len(f)
    log('chunk %d from %d: %d keys (%d before folding), %d surfaces' % (chunk, chunk_from, len(rep), len(tris), len(S)))
    return S, keys


def finish(S, rows, refs, notes, work, out, folder, source, shown=None, maps=(), surfs_per_model=40, tris_per_model=60000, log=print, keys=None):
    """surfaces (corners, normals, uv, faces, material) + material rows -> models in one zone, ready as a mod folder.
    keys (KINO-PERF-149b): one grid key per surface -> models never mix keys, each key gets its own whole-unit origin."""
    if any(len(s) > 5 and s[5] for s in S):
        # batch6: extras need the batch5 custom_ff_core writer (0001: cast_extras /
        # u1../c0../vt + ul/cl). Against the unpatched core this refuses loudly
        # instead of letting write_cast drop or choke on them; a map without
        # extras never reaches here and builds exactly as before.
        if not hasattr(C, 'cast_extras'):
            raise C.BadInput('surfaces carry %s but custom_ff_core has no extras writer; merge batch5 0001-custom_ff_core first'
                             % sorted({k for s in S if len(s) > 5 for k in s[5]}))
        drop_w = os.environ.get('BW_DROP_TANGENT_HANDEDNESS', '0') == '1'
        S2 = []
        for s in S:
            if len(s) > 5 and np.asarray(s[5].get('vt', np.zeros((0, 3)))).shape[1:] == (4,):
                if not drop_w:
                    raise C.BadInput('CAST vt is VEC3: tangent handedness (w) has no CAST home (batch4 sidecar); '
                                     'set BW_DROP_TANGENT_HANDEDNESS=1 to drop it as an explicit caller decision')
                s = s[:5] + ({**s[5], 'vt': np.asarray(s[5]['vt'])[:, :3]},)
                log('tangent handedness dropped by BW_DROP_TANGENT_HANDEDNESS=1 (%s)' % s[4])
            S2.append(s)
        S = S2
    ats = {}
    if keys is None:
        S.sort(key=lambda s: tuple(np.floor(s[0].mean(0)[:2] / 400)))
        groups = [S]
    else:
        by = collections.defaultdict(list)
        for s, k in zip(S, keys):
            by[k].append(s)
        order = sorted(k for k in by if k != WHOLE) + ([WHOLE] if WHOLE in by else [])
        groups = []
        for k in order:
            g = by[k]
            if k == WHOLE:
                at = np.zeros(3)
            else:
                v = np.concatenate([s[0] for s in g]).astype(np.float64)
                at = np.round((v.min(0) + v.max(0)) / 2)
            g = [((s[0] - at).astype('f4'),) + tuple(s[1:]) for s in g]
            g.sort(key=lambda s: tuple(np.floor((s[0].mean(0) + at)[:2] / 400)))
            groups.append(g)
            ats[id(g)] = (k, at)
    models, mkey = [], []
    for g in groups:
        cur, n = [], 0
        for s in g:
            if cur and (len(cur) >= surfs_per_model or n + len(s[3]) > tris_per_model):
                models.append(cur); mkey.append(ats.get(id(g))); cur, n = [], 0
            cur.append(s); n += len(s[3])
        if cur or keys is None:
            models.append(cur); mkey.append(ats.get(id(g)))
    side = os.path.join(work, 'materials.json')
    json.dump({'materials': rows}, open(side, 'w', encoding='utf-8'), indent=1)
    infos = []
    for i, ss in enumerate(models):
        name = '%s_%02d' % (folder, i + 1)
        c = os.path.join(work, name + '.cast')
        C.write_cast(c, name, ss, {s[4]: refs[s[4]] for s in ss})
        far = max(float(np.linalg.norm(s[0], axis=1).max()) for s in ss)
        infos.append({'name': name, 'source': os.path.basename(source), 'cast': c, 'radius': far, 'placement': None, 'surfaces': len(ss),
                      'verts': sum(len(s[0]) for s in ss), 'tris': sum(len(s[3]) for s in ss), 'turned': 0})
        if mkey[i] is not None:
            v = np.concatenate([s[0] for s in ss])
            infos[-1].update(at=[int(x) for x in mkey[i][1]], lo=v.min(0).round(2).tolist(), hi=v.max(0).round(2).tolist(), chunk=mkey[i][0])
        log('%s: %d surfaces, %d verts, %d tris' % (name, len(ss), infos[-1]['verts'], infos[-1]['tris']))
    zone, lk = 'kmod_' + folder, C.linker_exe()
    ff, _p = C.linker_build(lk, C.linker_profile(lk), zone, side, infos, os.path.join(work, 'build'), log)
    mod, _g = C.write_mod(out, folder, ff, zone, infos, {'gsc': 'none', 'name': shown or folder, 'author': 'Blackwing',
                                                        'source_label': "the owner's BO3 install (GrayWolf)"}, notes, log=log)
    if maps:                                                                 # loaded on these maps only
        p = os.path.join(mod, 'mod.json')
        with open(p, encoding='utf-8') as f:
            j = json.load(f)
        j['zone_maps'] = list(maps)
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(j, f, indent=4)
    return mod


if __name__ == '__main__':
    a = argparse.ArgumentParser()
    a.add_argument('glb'); a.add_argument('--folder', required=True); a.add_argument('--box', type=float, nargs=6, required=True)
    a.add_argument('--origin', type=float, nargs=3, required=True); a.add_argument('--out', default=r'E:\zm_bo7_custom_ff'); a.add_argument('--name')
    a.add_argument('--tris', type=int, default=350000); a.add_argument('--mats', type=int, default=170); a.add_argument('--tex', type=int, default=512)
    a.add_argument('--skip', nargs='*', default=[]); a.add_argument('--bright', type=float, default=1.0)
    a.add_argument('--detail', type=float, default=0, help='props simpler: corners closer than this many inches become one (0 = original)')
    a.add_argument('--maps', nargs='*', default=[], help='BO7 maps that load the zone, at most 4, e.g. zm_sat_firefly')
    a.add_argument('--baked', type=float, metavar='GAIN', help="the light of the BO3 map itself (its lamps with shadows), GAIN = how bright, e.g. 4")
    a.add_argument('--light', type=float, nargs=3, help='light of its own, r g b: 1 1 1 = as bright as the picture')
    o = a.parse_args()
    print(build(o.glb, o.folder, o.box[:3], o.box[3:], o.origin, o.out, o.tris, o.mats, o.tex, skip=o.skip, shown=o.name, bright=o.bright, maps=o.maps, detail=o.detail, light=o.light, baked={"gain": o.baked} if o.baked else None))
