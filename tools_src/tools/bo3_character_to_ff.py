r"""bo3_character_to_ff.py (12-04): an ORIGINAL BO3 character (GrayWolf: *_LOD0.cast + images, body and head as folders) on the BO7 zombie / human
skeleton -> a custom BO7 model with moving bones in one zone (mod.ff) that Stock Mod Zones loads.

  py -3.12 tools\bo3_character_to_ff.py <body folder> [<head folder> ...] --folder bw_ch_x --model bw_ch_x [--out DIR]
  py -3.12 tools\bo3_character_to_ff.py --skeleton <BO7 body.cast>        once: reads BO7's bones out of the owner's own export

Every BO3 corner is moved with its bones from the BO3 stand to the BO7 stand, then it hangs on BO7's bone with the same name (a bone BO7 does not
have: its nearest parent). BO7's own animations bind by bone name. Whether a model moves right is only known after a live test.
Never starts the game, never installs."""
import argparse, json, os, shutil, struct, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import custom_ff_core as C
import bo3_gun_to_ff as G
_H = os.path.dirname(os.path.abspath(__file__))
SKEL = next((p for p in (os.path.join(d, 'data', 'bo7_human_skeleton.json') for d in (os.path.dirname(_H), _H)) if os.path.isfile(p)),
            os.path.join(os.path.dirname(_H), 'data', 'bo7_human_skeleton.json'))                   # beside the tools or inside the EXE
CM = 1 / 2.54
RT = {b'b\0': (1, np.uint8), b'h\0': (1, np.uint16), b'i\0': (1, np.uint32), b'l\0': (1, np.uint64), b'f\0': (1, np.float32),
      b'd\0': (1, np.float64), b'2v': (2, np.float32), b'3v': (3, np.float32), b'4v': (4, np.float32)}


def unpack_mesh_colors(props):
    """Normalize CAST packed cN layers to floats without changing existing float layers."""
    for key, values in props.items():
        if key.startswith('c') and key[1:].isdigit() and values.ndim == 1 and values.dtype == np.uint32:
            # CastColor.fromInteger specifies low byte red, high byte alpha.
            rgba = np.ascontiguousarray(values, dtype='<u4').view(np.uint8).reshape(-1, 4)
            props[key] = rgba.astype(np.float32) / np.float32(255)


def read(path):
    """-> bones [name, parent, world position, local position, local rotation, world matrix], meshes [dict with vp vn u0 f mi wb wv m]"""
    with open(path, 'rb') as f:
        d = f.read()
    if d[:4] != b'cast':
        raise C.BadInput('not a cast file: ' + path)

    def node(p):
        nid, size, h, np_, nk = struct.unpack_from('<IIQII', d, p)
        q, pr, ks = p + 24, {}, []
        for _ in range(np_):
            t, nl, c = struct.unpack_from('<2sHI', d, q)
            q += 8
            n = d[q:q + nl].decode()
            q += nl
            if t[:1] == b's':
                z = d.index(b'\0', q)
                pr[n], q = d[q:z].decode(), z + 1
            else:
                k, dt = RT[t]
                a = np.frombuffer(d, dt, c * k, q)
                pr[n], q = (a.reshape(-1, k) if k > 1 else a), q + a.nbytes
        while q < p + size:
            k, q = node(q)
            ks.append(k)
        return (nid, h, pr, ks), p + size
    root = node(16)[0]
    bones, meshes, mats = [], [], {}

    def walk(n):
        nid, h, pr, ks = n
        if nid == C.CAST['bone']:
            bones.append([pr['n'].lower(), int(np.int32(np.uint32(pr['p'][0]))) if 'p' in pr else -1, pr.get('wp'), pr['lp'][0].astype(float), pr['lr'][0].astype(float)])
        elif nid == C.CAST['material']:
            mats[h] = pr['n']
        elif nid == C.CAST['mesh']:
            unpack_mesh_colors(pr)
            meshes.append(pr)
        for k in ks:
            walk(k)
    walk(root)
    W = []
    for b in bones:                                                           # world places out of the local ones
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = rot(b[4]), b[3]
        W.append(W[b[1]] @ M if b[1] >= 0 else M)
    for b, M in zip(bones, W):
        b[2] = M[:3, 3].copy()
        b.append(M)
    for m in meshes:
        m['m'], m['f'] = mats.get(int(m['m'][0])) if 'm' in m else None, m['f'].astype(np.int64).reshape(-1, 3)
    return bones, meshes


def rot(q):
    x, y, z, w = np.asarray(q, float) / (np.linalg.norm(q) + 1e-12)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def turn(a, b):
    """smallest turn from direction a to direction b"""
    a, b = a / (np.linalg.norm(a) + 1e-12), b / (np.linalg.norm(b) + 1e-12)
    v, c = np.cross(a, b), float(a @ b)
    if c < -0.9 or np.linalg.norm(v) < 1e-9:
        return np.eye(3)
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K / (1 + c)


NEXT = {'j_mainroot': 'j_spinelower', 'j_spinelower': 'j_spineupper', 'j_spineupper': 'j_spine4', 'j_spine4': 'j_neck', 'j_neck': 'j_head'}
for s in ('le', 'ri'):
    NEXT.update({'j_hip_' + s: 'j_knee_' + s, 'j_knee_' + s: 'j_ankle_' + s, 'j_ankle_' + s: 'j_ball_' + s, 'j_clavicle_' + s: 'j_shoulder_' + s,
                 'j_shoulder_' + s: 'j_elbow_' + s, 'j_elbow_' + s: 'j_wrist_' + s, 'j_wrist_' + s: 'j_mid_%s_1' % s})
    for f in ('index', 'mid', 'ring', 'pinky', 'thumb'):
        NEXT.update({'j_%s_%s_1' % (f, s): 'j_%s_%s_2' % (f, s), 'j_%s_%s_2' % (f, s): 'j_%s_%s_3' % (f, s), 'j_%s_%s_3' % (f, s): 'j_%s_%s_3' % (f, s)})


def _tangent(m):
    """batch7: a CAST vt (v3) worth carrying, or None. Zero/non-finite/wrong-shape rows
    refuse by name -- emitting them would hand the linker a tangent nobody authored."""
    if 'vt' not in m:
        return None
    t = np.asarray(m['vt'], float)
    if t.shape != (len(m['vp']), 3) or not np.isfinite(t).all() or (np.linalg.norm(t, axis=1) == 0).any():
        raise C.BadInput('character vt must be finite nonzero v3 per vertex, got %s; refusing' % (t.shape,))
    return t


def put_on(body, bones, meshes):
    """a head is saved in the direction of its own first bone: turn it so that this bone lies on the same bone of the body"""
    at = {b[0]: b[5] for b in body}
    b0 = next((b for b in bones if b[0] in at), None)
    if b0 is None:
        raise C.BadInput('body and head have no bone in common')
    M = at[b0[0]] @ np.linalg.inv(b0[5])
    for b in bones:
        b[5] = M @ b[5]
        b[2] = b[5][:3, 3].copy()
    for m in meshes:
        m['vp'], m['vn'] = m['vp'] @ M[:3, :3].T + M[:3, 3], m['vn'] @ M[:3, :3].T
        if _tangent(m) is not None:   # batch7: vt is a direction; M is built from bone rotations only (no scale/mirror), so the linear part is exact
            m['vt'] = np.asarray(m['vt'], float) @ M[:3, :3].T


def retarget(bones, skel):
    """for each BO3 bone: (BO7 bone number, turn 3x3, move) so that p' = turn @ p + move"""
    at7 = {b['name']: i for i, b in enumerate(skel)}
    at3 = {b[0]: i for i, b in enumerate(bones)}
    own = []
    for b in bones:
        n, p = b[0], b
        while n not in at7 and p[1] >= 0:
            p = bones[p[1]]
            n = p[0]
        own.append(n if n in at7 else 'j_spine4' if 'j_spine4' in at7 else skel[0]['name'])
    out = {}
    for n in set(own):
        p7 = np.array(skel[at7[n]]['wp'], float)
        if n not in at3:
            out[n] = (at7[n], np.eye(3), np.zeros(3))
            continue
        p3, R, k = bones[at3[n]][2], np.eye(3), NEXT.get(n)
        p = skel[at7[n]]['parent']
        if k and k != n and k in at3 and k in at7:
            R = turn(bones[at3[k]][2] - p3, np.array(skel[at7[k]]['wp']) - p7)
        elif p >= 0 and skel[p]['name'] in at3 and NEXT.get(skel[p]['name']) == n:  # last bone of a finger, the head: goes on like its parent
            q = skel[p]['name']
            R = turn(p3 - bones[at3[q]][2], p7 - np.array(skel[p]['wp'])) if n != 'j_head' else np.eye(3)
        out[n] = (at7[n], R, p7 - R @ p3)
    for n in list(out):                                                      # twist bones go with the bone they sit on
        if n not in NEXT and n.startswith('j_') and n not in ('j_head', 'j_helmet'):
            q = skel[out[n][0]]['parent']
            if q >= 0 and skel[q]['name'] in out:
                out[n] = (out[n][0],) + out[skel[q]['name']][1:]
    if 'j_head' in out:
        for n in ('tag_eye', 'j_helmet'):
            if n in out:
                out[n] = (out[n][0],) + out['j_head'][1:]
    return [out[n] for n in own]


def bind(m, rt, with_tangent=False):
    """mesh on the BO7 stand: positions, normals, BO7 bones (n, 4), weights (n, 4).
    with_tangent=True appends the skinned vt (or None): the SAME weight-blended bone
    rotations the normals take, renormalised (batch7 -- vt used to be dropped at
    cast_extras(tangent=False) because nothing transformed it). The rotations are
    proper (turn()/identity), so no mirror or scale hides here; a blend that cancels
    to zero refuses. Retarget quality (turn() identity for near-opposite bones, twist
    unmodelled) applies to positions/normals/vt alike -- vt stays consistent with the
    deformation actually applied. CAST vt is v3: no bitangent sign exists to preserve,
    and orient_faces re-winding does not change tangent xyz."""
    n, k = len(m['vp']), max(1, int(m['mi'][0]) if 'mi' in m else 1)
    wb = m['wb'].astype(int).reshape(n, k) if 'wb' in m else np.zeros((n, 1), int)
    wv = m['wv'].astype(float).reshape(n, -1)[:, :k] if 'wv' in m else np.ones((n, 1))
    wv = wv / np.maximum(wv.sum(1), 1e-9)[:, None]
    Rm, Tm, to = np.array([r[1] for r in rt]), np.array([r[2] for r in rt]), np.array([r[0] for r in rt])
    v, nr = m['vp'].astype(float), m['vn'].astype(float)
    p = (wv[..., None] * (np.einsum('nkij,nj->nki', Rm[wb], v) + Tm[wb])).sum(1)
    q = (wv[..., None] * np.einsum('nkij,nj->nki', Rm[wb], nr)).sum(1)
    q /= np.linalg.norm(q, axis=1)[:, None] + 1e-9
    W = np.zeros((n, len(Rm) and max(to) + 1))
    np.add.at(W, (np.arange(n)[:, None].repeat(k, 1), to[wb]), wv)
    o = np.argsort(-W, axis=1)[:, :4]
    w = np.take_along_axis(W, o, 1)
    w[w < 0.01] = 0
    out = (p, q, np.where(w > 0, o, o[:, :1]), w / w.sum(1)[:, None])
    if not with_tangent:
        return out
    t = _tangent(m)
    if t is None:
        return out + (None,)
    g = (wv[..., None] * np.einsum('nkij,nj->nki', Rm[wb], t)).sum(1)
    ln = np.linalg.norm(g, axis=1)
    if (ln < 1e-9).any():
        raise C.BadInput('skinned vt blend cancels to zero on %d vertex(es); refusing an invented tangent' % int((ln < 1e-9).sum()))
    return out + (g / ln[:, None],)


def write_cast(path, model, surfaces, materials, skel):
    """like custom_ff_core.write_cast, but with BO7's skeleton and up to 4 bones per corner; inches"""
    c = [1000]

    def nh():
        c[0] += 1
        return c[0]
    mats, mh = [], {}
    for name in sorted({s[4] for s in surfaces}):
        files, props = [], [C._prop('n', 's', name), C._prop('t', 's', 'pbr')]
        unknown = set(materials.get(name) or {}) - set(C.CAST_MATERIAL_SLOTS)
        if unknown:
            raise C.BadInput('material %s: slots %s are not documented CAST slots; refusing silent loss' % (name, sorted(unknown)))
        for slot in C.CAST_MATERIAL_SLOTS:
            if not (materials.get(name) or {}).get(slot):
                continue
            fh = nh()
            files.append(C._node(C.CAST['file'], fh, [C._prop('p', 's', materials[name][slot])]))
            props.append(C._prop(slot, 'l', [fh]))
        mh[name] = nh()
        mats.append(C._node(C.CAST['material'], mh[name], props, files))
    meshes = []
    for i, surf in enumerate(surfaces):
        if len(surf) not in (7, 8):
            raise C.BadInput('character cast surface must be (pos, nrm, uv, faces, material, wb, wv[, extras])')
        pos, nrm, uv, faces, mn, wb, wv = surf[:7]
        extra, ul, cl = C._cast_extra_props(surf[7] if len(surf) == 8 else None, len(pos))
        meshes.append(C._node(C.CAST['mesh'], nh(), [
            C._prop('n', 's', '%s_s%d' % (model, i)), C._prop('vp', 'v3', pos.astype('f4')), C._prop('vn', 'v3', nrm.astype('f4')), C._prop('u0', 'v2', uv.astype('f4')),
            C._prop('ul', 'b', [ul])] + ([C._prop('cl', 'b', [cl])] if cl else []) + extra + [C._prop('mi', 'b', [4]), C._prop('wb', 'b', wb.astype(np.uint8).reshape(-1)), C._prop('wv', 'f', wv.astype('f4').reshape(-1)),
            C._prop('f', 'h', faces.reshape(-1)), C._prop('m', 'l', [mh[mn]])]))
    bones = [C._node(C.CAST['bone'], nh(), [C._prop('n', 's', b['name']), C._prop('p', 'i', [b['parent'] & 0xFFFFFFFF]),
                                            C._prop('lp', 'v3', np.array([b['lp']], 'f4') * CM), C._prop('lr', 'v4', np.array([b['lr']], 'f4'))]) for b in skel]
    mdl = C._node(C.CAST['model'], nh(), [C._prop('n', 's', model)], [C._node(C.CAST['skeleton'], nh(), [], bones)] + meshes + mats)
    with open(path, 'wb') as f:
        f.write(struct.pack('<IIII', 0x74736163, 1, 1, 0) + C._node(C.CAST['root'], nh(), [], [mdl]))


def make_skeleton(cast, out=SKEL):
    bones, _m = read(cast)
    keep = [i for i, b in enumerate(bones) if not b[0].startswith('bone_')]    # names that are only known as numbers
    if any(bones[i][1] >= 0 and bones[i][1] not in keep for i in keep):
        raise C.BadInput('a named bone hangs on an unnamed one')
    new = {o: i for i, o in enumerate(keep)}
    s = [{'name': bones[i][0], 'parent': new.get(bones[i][1], -1), 'wp': bones[i][2].tolist(), 'lp': bones[i][3].tolist(), 'lr': bones[i][4].tolist()} for i in keep]
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(s, f, indent=0)
    return s


def build(srcs, folder, model, out, shown=None, skeleton=SKEL, linker=True, log=print):
    C.check_folder_name(folder)
    if not os.path.isfile(skeleton):
        raise C.BadInput('no BO7 skeleton yet: run this tool once with --skeleton <a BO7 body exported by GrayWolf>')
    with open(skeleton, encoding='utf-8') as f:
        skel = json.load(f)
    work = os.path.join(out, '_work_' + folder)
    shutil.rmtree(work, ignore_errors=True)
    tex = os.path.join(work, 'textures')
    os.makedirs(tex)
    rows, refs, notes, surfs, body, out_ = [], {}, [], [], None, set()
    for src in srcs:
        cast = G.read(src)[0]
        bones, meshes = read(cast)
        if body is None:
            body = bones
        else:
            put_on(body, bones, meshes)
        rt, side_ = retarget(bones, skel), G.Side(src)
        for m in meshes:
            own = C.material_name(folder, m['m'])
            if own in out_:
                continue
            if own not in refs:
                b = G.best_material(side_, m['m'], own, tex)
                if b is None:
                    out_.add(own)
                    notes.append(m['m'] + ': see-through, left out')
                    continue
                row, refs[own], note = b
                rows.append(row)
                notes += [note] if note else []
            p, n, wb, wv, vt = bind(m, rt, with_tangent=True)
            p, n = (p * CM).astype('f4'), n.astype('f4')   # uniform CM: directions unchanged
            f, _t = C.orient_faces(p, n, m['f'])
            for old, ff in C.split_surface(len(p), f):
                ex = C.cast_extras(m, old, tangent=False)
                if vt is not None:
                    ex['vt'] = vt[old]   # the skinned tangent, never the source rows verbatim
                surfs.append((p[old], n[old], m['u0'][old], ff, own, wb[old], wv[old], ex))
        log('%s: %d bones, %d meshes' % (os.path.basename(cast), len(bones), len(meshes)))
    if not surfs:
        raise C.BadInput('nothing solid in this character')
    P = np.concatenate([s[0] for s in surfs])
    side = os.path.join(work, 'materials.json')
    with open(side, 'w', encoding='utf-8') as f:
        json.dump({'materials': rows}, f, indent=1)
    c = os.path.join(work, model + '.cast')
    write_cast(c, model, surfs, refs, skel)
    info = {'name': model, 'source': ' + '.join(os.path.basename(s) for s in srcs), 'cast': c, 'radius': float(np.linalg.norm(P, axis=1).max()), 'placement': None,
            'surfaces': len(surfs), 'verts': len(P), 'tris': sum(len(s[3]) for s in surfs), 'turned': 0}
    log('%s: %d surfaces, %d verts, %d tris, %d bones, size %s .. %s inches' % (model, info['surfaces'], info['verts'], info['tris'], len(skel), P.min(0).round(1), P.max(0).round(1)))
    if not linker:
        return c
    zone, lk = 'kmod_' + folder, C.linker_exe()
    ff, _p = C.linker_build(lk, C.linker_profile(lk), zone, side, [info], os.path.join(work, 'build'), log)
    mod, _g = C.write_mod(out, folder, ff, zone, [info], {'gsc': 'none', 'name': shown or folder, 'author': 'Blackwing', 'source_label': "the owner's BO3 install (GrayWolf)"}, notes, log=log)
    return mod


if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('src', nargs='*'); a.add_argument('--folder'); a.add_argument('--model'); a.add_argument('--name')
    a.add_argument('--out', default=C.staging_dir()); a.add_argument('--skeleton'); a.add_argument('--cast-only', action='store_true')
    o = a.parse_args()
    if o.skeleton:
        print(len(make_skeleton(o.skeleton)), 'bones written to', SKEL)
    if o.src:
        if not o.folder:
            a.error('--folder is missing')
        print(build(o.src, o.folder, o.model or o.folder, o.out, o.name, linker=not o.cast_only))
