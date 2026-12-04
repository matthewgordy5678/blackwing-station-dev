r"""bo3_map_room_to_ff.py (12-04): a piece of an ORIGINAL BO3 map (GrayWolf map export: maps\<map>.glb + .materials.json + ..\images) -> custom
BO7 models in one zone (mod.ff) that Stock Mod Zones loads. Real BO3 geometry and textures, look only: no collision, no navmesh, no light.

  py -3.12 tools\bo3_map_room_to_ff.py <maps\zm_theater.glb> --folder bw_kino_lobby --box -425 -1890 40 425 -755 600 --origin 0 -1320 80 [--tris 350000] [--tex 512]

Box and origin are in BO3 units. Every model keeps the same origin: put all of them at the same place with the same angles.
Writes only into --out (default E: work folder). Never starts the game, never installs."""
import argparse, collections, json, os, shutil, struct, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import custom_ff_core as C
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
            self.mats = {m['name']: m for m in json.load(f)['materials']}

    def acc(self, i):
        a = self.j['accessors'][i]
        v, c, d = self.j['bufferViews'][a['bufferView']], NC[a['type']], np.dtype(DT[a['componentType']])
        o = v.get('byteOffset', 0) + a.get('byteOffset', 0)
        r = np.frombuffer(self.b[o:o + a['count'] * c * d.itemsize].tobytes(), d)
        return r.reshape(-1, c) if c > 1 else r

    def img(self, rel):
        p = os.path.normpath(os.path.join(os.path.dirname(self.path), rel))
        return p if os.path.isfile(p) else None


def matrix(nd):
    return np.array(nd['matrix'], float).reshape(4, 4).T if 'matrix' in nd else np.eye(4)


def thin(v, n, uv, t, d):
    """a prop with fewer triangles: corners in the same cube of d inches become one corner (same side and same part of the picture only)"""
    k = np.column_stack([np.floor(v / d), np.round(n * 0.8), np.floor(uv * 4)]).astype(np.int64)
    _u, first, inv = np.unique(k, axis=0, return_index=True, return_inverse=True)
    t = first[np.asarray(inv).reshape(-1)][t]
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
    if len(t):
        t = t[np.unique(np.sort(t, axis=1), axis=0, return_index=True)[1]]
    return t


def prim(mp, q, d, M, cache):
    """one primitive (positions, normals, uv, triangles) in its own space, props made simpler with detail d (0 = original)"""
    a = q['attributes']
    f = float(np.linalg.norm(M[:3, :3], axis=0).mean()) or 1.0                # size of this copy
    g = round(d / f * 4) / 4 if d else 0
    key = (a['POSITION'], q['indices'], g)
    if key not in cache:
        v, n = mp.acc(a['POSITION']), mp.acc(a['NORMAL'])
        uv = mp.acc(a['TEXCOORD_0']).astype(float) if 'TEXCOORD_0' in a else np.zeros((len(v), 2))
        uv = np.nan_to_num(np.clip(uv, -4096, 4096))                       # a few BO3 props have broken numbers there
        t = mp.acc(q['indices']).reshape(-1, 3).astype(np.int64)
        if g:
            t = thin(v, n, uv, t, g) if np.ptp(v, axis=0).max() > 2 * g else t[:0]
        cache[key] = (v, n, uv, t)
    return cache[key]


def collect(mp, lo, hi, skip, log, detail=0):
    """-> {material: [(pos, nrm, uv, faces, tris per area, node name)]}, only triangles with the middle in the box"""
    out, left, solid, cache = collections.defaultdict(list), collections.Counter(), {}, {}
    for nd in mp.j['nodes']:
        if 'mesh' not in nd:
            continue
        me, M = mp.j['meshes'][nd['mesh']], matrix(nd)
        for q in me['primitives']:
            a = mp.j['accessors'][q['attributes']['POSITION']]
            c = np.array([[x, y, z] for x in (a['min'][0], a['max'][0]) for y in (a['min'][1], a['max'][1]) for z in (a['min'][2], a['max'][2])])
            c = c @ M[:3, :3].T + M[:3, 3]
            if (c.min(0) > hi).any() or (c.max(0) < lo).any():
                continue
            gm = mp.j['materials'][q['material']]
            name, al = gm['name'], (mp.mats.get(gm['name']) or {}).get('alpha')
            if al in ('cutout', 'auto') and name not in solid:
                solid[name] = holes(mp, mp.mats[name])[0]
            if solid.get(name, 1) < 0.45 or al == 'blend' or 'decal' in name or any(s in name or s in me['name'] for s in skip):
                left[al or 'skip'] += 1
                continue
            prop = not nd.get('name', '').startswith(('world', 'terrain', 'brushmodel'))
            v, n, uv, t = prim(mp, q, detail if prop else 0, M, cache)
            v = v.astype(float) @ M[:3, :3].T + M[:3, 3]
            k = v[t].mean(1)
            t = t[((k > lo) & (k < hi)).all(1)]
            if not len(t):
                continue
            n = n.astype(float) @ np.linalg.inv(M[:3, :3])
            n /= np.linalg.norm(n, axis=1)[:, None] + 1e-9
            area = np.linalg.norm(np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]), axis=1).sum() / 2
            out[name].append([v, n, uv, t, area, me['name'], gm])
    log('left out (see-through / decals / skipped): %s' % dict(left))
    return out


def budget(parts, tris, nmat, log):
    """the big surfaces first: pieces with the fewest triangles per area stay, until the budget is full"""
    allp = [(p[4] / len(p[3]), m, i) for m, l in parts.items() for i, p in enumerate(l)]
    allp.sort(reverse=True)
    used, keep = 0, collections.defaultdict(list)
    for d, m, i in allp:
        p = parts[m][i]
        if used + len(p[3]) <= tris:
            used += len(p[3])
            keep[m].append(p)
    big = sorted(keep, key=lambda m: -sum(p[4] for p in keep[m]))
    for m in big[nmat:]:
        used -= sum(len(p[3]) for p in keep[m])
    log('%d tris of %d, %d materials of %d' % (used, sum(len(p[3]) for l in parts.values() for p in l), min(nmat, len(big)), len(parts)))
    return {m: keep[m] for m in big[:nmat]}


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
    a = np.tile(a, (-(-size[1] // h), -(-size[0] // w), 1))[:size[1], :size[0]]
    return np.dstack([a[..., :3] ** 2.2, a[..., 3]])


def bake(mp, m, gm, cap):
    """BO3's layers (base colour, masks, tints, tiling) -> one sRGB colour picture, as GrayWolf's materials.json describes them"""
    pb = gm.get('pbrMetallicRoughness', {})
    base = mp.img((m.get('albedo') or {}).get('path') or '-')
    if not base and 'baseColorTexture' in pb:
        base = mp.img(mp.j['images'][mp.j['textures'][pb['baseColorTexture']['index']]['source']]['uri'])
    layers = m.get('layers') or []
    masks = [mp.img(l['mask']['path']) for l in layers if l.get('mask')]
    ref = next((x for x in masks if x), None) or mp.img((m.get('normal') or {}).get('path') or '-') if layers else base
    ref = ref or base
    if not ref:
        return None
    with Image.open(ref) as im:
        w, h = im.size
    c = cap * 2 if layers else cap
    f = max(1, max(w, h) / c)
    size = (C._pow2_floor(max(4, int(w / f))), C._pow2_floor(max(4, int(h / f))))
    flat = np.ones((size[1], size[0], 4), np.float32) * 0.2
    flat[..., 3] = 1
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
    else:
        rgb = None
        for l in layers:
            t = mp.img((l.get('albedo') or {}).get('path') or '-')
            sp2 = mp.img(next((x['path'] for x in m.get('sources', []) if x['semantic'] == '0x4ED66430'), '-'))
            if rgb is not None and sp2 and t and 'black_color' in t:          # second layer = metal: BO3 keeps its colour in the specular picture
                t, l = sp2, dict(l, tint=[0.8, 0.8, 0.8])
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
    return Image.fromarray((np.clip(rgb, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8))


def material(mp, gm, own, tex, cap, bright=1.0):
    m = mp.mats.get(gm['name']) or {}
    col = bake(mp, m, gm, cap)
    note = None if col else gm['name'] + ': no colour picture, grey'
    col = col or Image.new('RGB', (64, 64), (110, 105, 95))
    solid, hole = holes(mp, m)
    if hole is not None and 0 < solid < 1:                                   # torn edges: the cloth goes on instead of a black hole
        k = np.asarray(Image.fromarray((hole * 255).astype(np.uint8)).resize(col.size, Image.BILINEAR), float)[..., None] / 255
        a = np.asarray(col, float)
        col = Image.fromarray((a * k + (a * k).sum((0, 1)) / max(1, k.sum()) * (1 - k)).astype(np.uint8))
    if bright != 1:
        col = Image.fromarray(np.clip(np.asarray(col, float) * bright, 0, 255).astype(np.uint8))
    f = {x: os.path.join(tex, own + s) for x, s in (('a', '_col.png'), ('n', '_nrm.png'), ('g', '_gls.png'), ('o', '_occ.png'))}
    col.convert('RGBA').save(f['a'])
    q = mp.img((m.get('normal') or {}).get('path') or '-')
    (C._rgba(q, col.size) if q else Image.new('RGBA', col.size, (128, 128, 255, 255))).save(f['n'])
    ro = m.get('roughness') if isinstance(m.get('roughness'), dict) else {}
    r = mp.img(ro.get('path') or '-')
    (C._rgba(r, col.size) if r else Image.new('RGBA', col.size, (int(255 * (1 - m.get('roughness_value', 0.7))),) * 3 + (255,))).save(f['g'])
    o = mp.img((m.get('occlusion') or {}).get('path') or '-')
    (C._rgba(o, col.size) if o else Image.new('RGBA', col.size, (255, 255, 255, 255))).save(f['o'])
    return ({'name': own, 'alpha': 'opaque', 'techset': C.TECHSET, 'albedo': {'path': f['a']}, 'normal': {'path': f['n'], 'encoding': 'xy'},
             'roughness': {'path': f['g'], 'channel': ro.get('channel', 'r') if r else 'r', 'invert': bool(ro.get('invert', True)) if r else True},
             'occlusion': {'path': f['o'], 'channel': 'r'}}, {'albedo': f['a'], 'normal': f['n']}, note)


def holes(mp, m):
    """BO7 gets solid materials only. -> part of the picture that is solid (1.0 = no holes), mask"""
    q = (m.get('color_tint') or {}).get('mask') or {}
    if m.get('alpha') not in ('cutout', 'auto') or (m['alpha'] == 'auto' and q.get('channel') == 'a'):     # there the alpha is a colour mask
        return 1.0, None
    p = mp.img((m.get('alpha_map') or m.get('albedo') or {}).get('path') or '-')
    if not p:
        return 1.0, None
    with Image.open(p) as im:
        a = np.asarray(im.convert('RGBA'))[..., 3] > 255 * m.get('alpha_cutoff', 0.5)
    return float(a.mean()), a


def weld(pos, nrm, uv, t):
    """UVs near 0 (whole tiles taken off per triangle) and every vertex once"""
    if np.abs(uv[np.unique(t)]).max() > 4:
        c = t.reshape(-1)
        sh = np.repeat(np.floor(uv[t].min(1)), 3, axis=0)
        key, inv = np.unique(np.column_stack([c, sh.astype(np.int64)]), axis=0, return_inverse=True)
        o = key[:, 0]
        return pos[o], nrm[o], uv[o] - key[:, 1:], np.asarray(inv).reshape(-1, 3)
    u, inv = np.unique(t, return_inverse=True)
    return pos[u], nrm[u], uv[u], np.asarray(inv).reshape(-1, 3)


def build(glb, folder, lo, hi, origin, out, tris=350000, nmat=120, cap=512, surfs_per_model=40, tris_per_model=60000, skip=(), shown=None, bright=1.0, maps=(), detail=0, log=print):
    C.check_folder_name(folder)
    mp = Map(glb)
    origin = np.array(origin, float)
    parts = budget(collect(mp, np.array(lo, float), np.array(hi, float), skip, log, detail), tris, nmat, log)
    work = os.path.join(out, '_work_' + folder)
    shutil.rmtree(work, ignore_errors=True)
    tex = os.path.join(work, 'textures')
    os.makedirs(tex)
    rows, refs, notes, S, seen = [], {}, [], [], {}
    for m, l in parts.items():
        own = C.material_name(folder, m)
        if own in seen:
            raise C.BadInput('two materials get the same name: %s / %s' % (m, seen[own]))
        seen[own] = m
        row, refs[own], note = material(mp, l[0][6], own, tex, cap, bright)
        rows.append(row)
        notes += [note] if note else []
        P, N, U, T, o = [], [], [], [], 0
        for v, n, uv, t, _a, _nm, _g in l:
            v, n, uv, t = weld(v - origin, n, uv, t)
            P.append(v); N.append(n); U.append(uv); T.append(t + o)
            o += len(v)
        P, N, U, T = np.concatenate(P).astype('f4'), np.concatenate(N).astype('f4'), np.concatenate(U).astype('f4'), np.concatenate(T)
        T, _n = C.orient_faces(P, N, T)
        T = T[np.lexsort(np.floor(P[T].mean(1) / 200).T)]                  # neighbours together: each surface is one place
        for old, f in C.split_surface(len(P), T):
            S.append((P[old], N[old], U[old], f, own))
    S.sort(key=lambda s: tuple(np.floor(s[0].mean(0)[:2] / 400)))
    models, cur, n = [], [], 0
    for s in S:
        if cur and (len(cur) >= surfs_per_model or n + len(s[3]) > tris_per_model):
            models.append(cur); cur, n = [], 0
        cur.append(s); n += len(s[3])
    models.append(cur)
    side = os.path.join(work, 'materials.json')
    json.dump({'materials': rows}, open(side, 'w', encoding='utf-8'), indent=1)
    infos = []
    for i, ss in enumerate(models):
        name = '%s_%02d' % (folder, i + 1)
        c = os.path.join(work, name + '.cast')
        C.write_cast(c, name, ss, {s[4]: refs[s[4]] for s in ss})
        far = max(float(np.linalg.norm(s[0], axis=1).max()) for s in ss)
        infos.append({'name': name, 'source': os.path.basename(glb), 'cast': c, 'radius': far, 'placement': None, 'surfaces': len(ss),
                      'verts': sum(len(s[0]) for s in ss), 'tris': sum(len(s[3]) for s in ss), 'turned': 0})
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
    o = a.parse_args()
    print(build(o.glb, o.folder, o.box[:3], o.box[3:], o.origin, o.out, o.tris, o.mats, o.tex, skip=o.skip, shown=o.name, bright=o.bright, maps=o.maps, detail=o.detail))
