"""bo3_own_map_things.py (12-04): the step "things" of bo3_own_map.py: what stands IN a BO3 map and moves or is bought: doors, debris, perk machines, Pack-a-Punch, gum machines, Wunderfizz,
box, guns on the walls. Every thing becomes one model with the original shape, pictures and the light of its place, all in one zone (bw_own_<map>_things)."""
import json, os, re, shutil, struct
import numpy as np
from PIL import Image
import bo3_map_room_to_ff as R
import bo3_gun_to_ff as G
import custom_ff_core as C
CM = 1 / 2.54
PAP, BOX, GUM, FIZZ = 'p7_zm_vending_packapunch', 'p7_zm_der_magic_box', 'p7_zm_zod_bubblegum_machine_with_lion', 'p7_fxanim_zm_vending_wonder_body_mod'


def turn(a):
    """CoD angles (down, left, roll) -> matrix with forward, left, up as columns"""
    (sp, sy, sr), (cp, cy, cr) = np.sin(np.radians(a)), np.cos(np.radians(a))
    return np.array([[cp * cy, sr * sp * cy - cr * sy, cr * sp * cy + sr * sy], [cp * sy, sr * sp * sy + cr * cy, cr * sp * sy - sr * cy], [-sp, sr * cp, cr * cp]])


def wanted(r):
    """-> [{name, at (where the model's own middle stands), parts, use}]; parts = [('model', name, pos, angles)] or [('brush', '*18')]"""
    out = []
    for i, d in enumerate(r['doors']):
        ps = [('model', m['model'], m['pos'], m['angles']) for m in d['models']] + [('brush', b) for b in d['brushes']]
        if ps:
            out.append({'name': 'door%d' % i, 'use': ['door', i], 'at': d['at'][0], 'parts': ps})
    one = {}
    for i, p in enumerate(r['props']):
        m = 'boards' if p['kind'] == 'window' else p.get('gun') or {'perk': p.get('model'), 'pap': p.get('model') or PAP, 'box': p.get('model') or BOX, 'gum': p.get('model') or GUM, 'wunderfizz': p.get('model') or FIZZ}.get(p['kind'])
        if not m or p.get('floor') is None:
            continue
        t = one.get(m)
        if not t:
            t = one[m] = {'name': re.sub(r'[^a-z0-9]+', '_', re.sub(r'^(p7_|p6_|wpn_)?(t7_|zm_)?', '', m.lower())).strip('_')[:34], 'use': ['prop', []], 'at': None, 'parts': [('boards',) if m == 'boards' else ('model', m, [0, 0, 0], [0, 0, 0])], 'where': []}
            out.append(t)
        t['use'][1].append(i)
        t['where'].append(p.get('gun_at') or p['pos'])
    return out


def last_pose(path):
    """where the part of a BO3 animation is at the end -> (place in inches, 3x3 matrix)"""
    import bo3_character_to_ff as H
    with open(path, 'rb') as f:
        d = f.read()

    def node(p):
        size, np_ = struct.unpack_from('<I', d, p + 4)[0], struct.unpack_from('<I', d, p + 16)[0]
        q, pr, out = p + 24, {}, []
        for _ in range(np_):
            ty, nl, c = struct.unpack_from('<2sHI', d, q)
            n, q = d[q + 8:q + 8 + nl].decode(), q + 8 + nl
            if ty[:1] == b's':
                z = d.index(0, q)
                pr[n], q = d[q:z].decode(), z + 1
            else:
                k, dt = H.RT[ty]
                a = np.frombuffer(d, dt, c * k, q)
                pr[n], q = a.reshape(-1, k) if k > 1 else a, q + a.nbytes
        if 'kp' in pr:
            out.append(pr)
        while q < p + size:
            o, q = node(q)
            out += o
        return out, p + size
    at, q = {'tag_origin': np.zeros(3), 'tag_animate': np.zeros(3)}, np.array([0, 0, 0, 1.])
    for c in node(16)[0]:
        if c['kp'] in ('tx', 'ty', 'tz') and c['nn'] in at:
            at[c['nn']]['xyz'.index(c['kp'][1])] = c['kv'][-1] * CM
        elif c['kp'] == 'rq' and c['nn'] == 'tag_animate':
            q = c['kv'][-1].astype(float)
    x, y, z, w = q / np.linalg.norm(q)
    M = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    return at['tag_origin'] + at['tag_animate'], M


def boards(src):
    """the six boards of a closed window"""
    d = os.path.join(src.out, 'bo3_anims', 'bo3', 'anims')
    f = [os.path.join(d, 'o_zombie_board_%d_repair.cast' % k) for k in range(1, 7)]
    if not all(map(os.path.isfile, f)):
        src.call('graywolf_export', zones=['zone' + chr(92) + 'zm_prototype.ff'], assets=['anim:o_zombie_board_%d_repair' % k for k in range(1, 7)], out_name='bo3_anims', anim_format=['cast'])
    return [('p7_anim_zm_barricade_board_0%d' % (k + 1), *last_pose(p)) for k, p in enumerate(f)]


def brush_places(glb):
    """{'18': 4x4 matrix}: where BO3 puts every script_brushmodel. The exporter leaves them all at (0, 0, 0); the place is in the entity
    (origin, angles). Without this every door model lies at the map's zero point, the leaves of a double door on each other (Station thread, 12-22)"""
    import bo3_whole_map_to_ff as W
    out = {}
    for e in W.entities(os.path.splitext(glb)[0] + '.map_ents'):
        m = str(e.get('model', ''))
        if m.startswith('*') and 'origin' in e:
            T = np.eye(4)
            T[:3, :3] = turn([float(v) for v in (e.get('angles') or '0 0 0').split()])
            T[:3, 3] = [float(v) for v in e['origin'].split()]
            out[m[1:]] = T
    return out


def door_slabs(glb, r):
    """{door id: (along, middle x, middle y, bottom z, width)} of the doors that are brushes: BO3's own closed door. The measured opening is narrower (up to one grid
    cell, the player's width), so a player could walk past a closed door at its side (found 12-23: Harvest 5 of 9 doors, The Giant 7 of 11)"""
    if not any(d.get('brushes') for d in r['doors']):
        return {}
    mp, pl, out = getattr(R, '_bw_full_map', R.Map)(glb), brush_places(glb), {}
    for d in r['doors']:
        v = [q[0] for b in d.get('brushes') or [] for q in brush(mp, b, pl)]
        if not v:
            continue
        v = np.concatenate(v)
        a, b = v.min(0), v.max(0)
        s = b - a
        if min(s[:2]) <= 96 < max(s[:2]) + 40 and s[2] >= 64 and max(s[:2]) >= 2 * min(s[:2]):          # a slab, not a heap of rubble or a stair full of planks
            out[d['id']] = ('x' if s[0] > s[1] else 'y', float(a[0] + b[0]) / 2, float(a[1] + b[1]) / 2, float(a[2]), float(max(s[:2])))
    return out


def brush(mp, name, places):
    """triangles of a moving brush of the map -> [(pos, normal, uv, faces, material)], world places"""
    out, key = [], 'brushmodel_%s/' % name[1:]
    for nd in mp.j['nodes']:
        if 'mesh' not in nd:
            continue
        me = mp.j['meshes'][nd['mesh']]
        if key not in me['name'] + '/' and key not in nd.get('name', '') + '/':
            continue
        M = places.get(name[1:], np.eye(4)) @ R.matrix(nd)
        for q in me['primitives']:
            a = q['attributes']
            uv = mp.acc(a['TEXCOORD_0']).astype(float) if 'TEXCOORD_0' in a else np.zeros((mp.j['accessors'][a['POSITION']]['count'], 2))
            out.append((mp.acc(a['POSITION']).astype(float) @ M[:3, :3].T + M[:3, 3], mp.acc(a['NORMAL']).astype(float) @ np.linalg.inv(M[:3, :3]), uv,
                        mp.acc(q['indices']).reshape(-1, 3).astype(np.int64), mp.j['materials'][q['material']]))
    return out


def short_name(folder, name, taken=()):
    """BO7 takes model names of up to 63 letters (Station: folder + zod_bubblegum_machine_with_lion has 66)"""
    n = ('%s_%s' % (folder, name))[:63].rstrip('_')
    k = 2
    while n in taken:
        n, k = '%s_%d' % (('%s_%s' % (folder, name))[:63 - len(str(k)) - 1].rstrip('_'), k), k + 1
    return n


def mesh(mp, name):
    """a model that only this BO3 map has, out of the map's own .glb, in its own frame -> [(pos, normal, uv, faces, material)], [] = not in there"""
    for me in mp.j['meshes']:
        if me['name'].split('/')[-1] == name:
            return [(mp.acc(q['attributes']['POSITION']).astype(float), mp.acc(q['attributes']['NORMAL']).astype(float), mp.acc(q['attributes']['TEXCOORD_0']).astype(float),
                     mp.acc(q['indices']).reshape(-1, 3).astype(np.int64), mp.j['materials'][q['material']]) for q in me['primitives']]
    return []


def make(glb, r, folder, out, gain=4.0, sky_gain=12.0, sky=(.55, .62, .75), cap=512, pixels=190e6, src=None, log=print, lifted=1.0):
    """-> {thing name: {'model', 'at', 'use'}}, the zone is written to out/folder"""
    import bo3_fetch as F
    mp, work, places = R.Map(glb), os.path.join(out, '_work_' + folder), brush_places(glb)
    shutil.rmtree(work, ignore_errors=True)
    tex = os.path.join(work, 'textures')
    os.makedirs(tex, exist_ok=True)                                         # 12-06: rmtree can leave a locked file behind (it ignores errors)
    own_src = src is None
    src = src or F.Source()
    things, bad, sides = [], [], {}
    try:
        for t in wanted(r):
            S = []
            ps = []
            for p in t['parts']:
                try:
                    ps += [('model', n, at, A) for n, at, A in boards(src)] if p[0] == 'boards' else [p]
                except (RuntimeError, OSError) as e:
                    bad.append('%s: %s' % (t['name'], str(e)[:120]))
            for p in ps:
                if p[0] == 'brush':
                    S += [(*q[:4], mp, q[4]['name'], q[4]) for q in brush(mp, p[1], places)]
                    continue
                if p[1].startswith('custom_'):                                 # 12-22 (Station thread): stands in the map's own file, not in BO3's
                    q = mesh(mp, p[1])
                    if q:
                        A, at = turn(p[3]) if np.ndim(p[3]) == 1 else p[3], np.array(p[2], float)
                        S += [(v @ A.T + at, n @ A.T, uv, f, mp, m['name'], m) for v, n, uv, f, m in q]
                        continue
                    if t['use'][0] == 'prop' and r['props'][t['use'][1][0]]['kind'] == 'box':
                        bad.append('%s: %s is not in the map file, the standard box stands there' % (t['name'], p[1]))
                        p = (p[0], BOX, *p[2:])
                try:
                    d = src.model(p[1])
                except (F.NotFound, RuntimeError) as e:
                    bad.append('%s: %s' % (t['name'], str(e)[:120]))
                    continue
                side = sides.setdefault(d, G.Side(d))
                _f, c = G.read(d)
                A, at = turn(p[3]) if np.ndim(p[3]) == 1 else p[3], np.array(p[2], float)
                S += [(m['vp'] * CM @ A.T + at, m['vn'] @ A.T, m['u0'].astype(float), np.asarray(m['f']).reshape(-1, 3).astype(np.int64), side, m['m'], None) for m in c['meshes']]
            if S:
                things.append((t, S))
    finally:
        if own_src:
            src.close()
    # the light of the place: what the faces of the thing get there, all together one colour
    from bo3_map_light import Light, lift
    b = np.concatenate([np.concatenate([s[0] for s in S]) + (0 if t['at'] else 0) for t, S in things if t['at']] + [np.array(w, float)[None] for t, _S in things for w in t.get('where', [])])
    li = Light(glb, b.min(0) - 400, b.max(0) + 400, 24, sky, log=log, later=True)
    li.prepare()
    P = []
    for t, _S in things:
        for w in t.get('where') or [t['at']]:
            for k, n in enumerate(((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1))):
                P += [(np.array(w, float) + np.array(n) * d + (0, 0, h), n) for d, h in ((26, 34), (40, 60))]
    e = li.at(np.array([p for p, _n in P]), np.array([n for _p, n in P], float), split=True)
    e = e[:, :3] + e[:, 3:] * sky_gain
    k, rows, refs, infos, notes, names, cols = 0, [], {}, [], list(bad), {}, {}
    for t, S in things:
        n = 10 * len(t.get('where') or [0])
        x = np.sort(e[k:k + n], axis=0)[n // 4:].mean(0) * gain                # places inside a wall are black: the brighter part counts
        k += n
        x = lift(x[None], lifted)[0]
        light = x / (1 + x.max())
        mod = short_name(folder, t['name'], {q['name'] for q in infos})
        surfs = []
        for pos, nrm, uv, f, side, mat, gm in S:
            gm = gm or {'name': mat}
            m = side.mats.get(mat) or {}
            if R.undrawn(m, mat):
                notes.append('%s: %s is a helper surface, BO3 never draws it' % (t['name'], mat))
                continue
            if m.get('alpha') == 'blend' or R.holes(side, m)[0] < .45:
                notes.append('%s: %s is see-through, left out' % (t['name'], mat))
                continue
            own = C.material_name(folder, '%s_%s' % (mat, t['name'][:12]))
            if own not in refs:
                key = (id(side), mat)
                if key not in cols:                                            # one set of pictures, however many things use it
                    base = C.material_name(folder, mat)
                    if side.img((m.get('albedo') or {}).get('path') or '-') or m.get('layers') or side is mp:
                        row, ref, note = R.material(side, gm, base, tex, cap)
                    else:
                        row, ref, note = G.material(mat, G.maps(os.path.join(side.src, 'images'), mat), base, tex)
                        for f_ in ref.values():
                            with Image.open(f_) as im:
                                q = R.small(im.convert('RGBA'), cap)
                            q.save(f_)
                        for f_ in (row['roughness']['path'], row['occlusion']['path']):
                            with Image.open(f_) as im:
                                q = R.small(im.convert('RGBA'), cap)
                            q.save(f_)
                    notes += [note] if note else []
                    cols[key] = row, ref
                row, refs[own] = cols[key]
                emi = os.path.join(tex, own + '_emi.png')
                with Image.open(row['albedo']['path']) as im:
                    R.glow_picture(im, light, 256).save(emi, compress_level=1)
                rows.append({**row, 'name': own, 'emissive': {'path': emi}})
            at = np.array(t['at'] or (0, 0, 0), float)
            v, n_, u, q = R.weld(pos - at, nrm, uv, f)
            n_ = np.nan_to_num(n_)
            n_ = n_ / np.maximum(np.linalg.norm(n_, axis=1), 1e-6)[:, None]
            n_[np.linalg.norm(n_, axis=1) < .5] = (0, 0, 1)
            v, n_, u = v.astype('f4'), n_.astype('f4'), u.astype('f4')
            q, _t = C.orient_faces(v, n_, q)
            surfs += [(v[o], n_[o], u[o], g, own) for o, g in C.split_surface(len(v), q)]
        if not surfs:
            notes.append(t['name'] + ': nothing solid in it')
            continue
        c = os.path.join(work, mod + '.cast')
        C.write_cast(c, mod, surfs, {s[4]: refs[s[4]] for s in surfs})
        a = np.concatenate([s[0] for s in surfs])
        infos.append({'name': mod, 'source': t['name'], 'cast': c, 'radius': float(np.linalg.norm(a, axis=1).max()), 'placement': None, 'surfaces': len(surfs),
                      'verts': len(a), 'tris': sum(len(s[3]) for s in surfs), 'turned': 0})
        names[t['name']] = {'model': mod, 'at': t['at'], 'use': t['use'], 'low': a.min(0).round(1).tolist(), 'high': a.max(0).round(1).tolist()}
        log('%-34s %2d surfaces %6d tris  light %s' % (t['name'], len(surfs), infos[-1]['tris'], light.round(2)))
    for x in bad:
        log('LEFT OUT', x)
    if not infos:
        return {}
    side = os.path.join(work, 'materials.json')
    with open(side, 'w', encoding='utf-8') as f:
        json.dump({'materials': rows}, f, indent=1)
    lk = C.linker_exe()
    ff, _p = C.linker_build(lk, C.linker_profile(lk), 'kmod_' + folder, side, infos, os.path.join(work, 'build'), log)
    mod, _g = C.write_mod(out, folder, ff, 'kmod_' + folder, infos, {'gsc': 'none', 'name': '%s things' % r['title'], 'author': 'Blackwing', 'source_label': "the owner's BO3 install (GrayWolf)"}, notes, log=log)
    p = os.path.join(mod, 'mod.json')
    with open(p, encoding='utf-8') as f:
        j = json.load(f)
    j['zone_maps'] = [r['host']]
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(j, f, indent=1)
    shutil.rmtree(work, ignore_errors=True)
    return names
