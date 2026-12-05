r"""bo3_walker.py (12-04): an ORIGINAL BO3 zombie (or any character) that WALKS, RUNS, HITS and DIES with its own BO3 moves in BO7.

BO7 takes our models but does not play BO3 moves on them (live v91, v92). So every move is cut into steps, each step is one still model, and the script
(own_map/walker.gsc) shows them one after another on top of a real BO7 zombie that does the thinking. The step goes with the way walked, so the feet do not slide.

  py -3.12 tools\bo3_walker.py build c_zom_der_zombie_body1+c_zom_der_zombie_head1 --short der1 [--keep .4] [--out E:\zm_bo7_custom_ff]
  py -3.12 tools\bo3_walker.py look  c_zom_der_zombie_body1+c_zom_der_zombie_head1 --picture steps.png       only a picture of the steps
  py -3.12 tools\bo3_walker.py moves zombie_base_run                                                         names of moves

Out: <out>\bw_walk_<short>\mod.ff (models bw_w_<short>_w0 ...) and walker.json (steps and the length of one round of steps). Only reads BO3, never starts or changes a game.
OFFLINE tool. In a match every player needs the same zone; two PCs are not tested."""
import argparse, json, os, shutil, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo3_character_to_ff as CH
import bo3_gun_to_ff as G
import bo3_view_pose as V
import custom_ff_core as C
OUT = r'E:\zm_bo7_custom_ff'
MOVES = {'w': ('ai_zombie_base_walk_ad_v1', 16), 'r': ('ai_zombie_base_run_ad_v1', 12), 'a': ('ai_zombie_base_ad_attack_v1', 12), 'd': ('ai_zombie_base_death_v1', 10)}
KINDS = {                                                                      # the zombies that are built: folders of BO3, part of the triangles, moves
    'der1': ('c_zom_der_zombie_body1+c_zom_der_zombie_head1', .27, 'ai_zombie_base_walk_ad_v1 30', 'ai_zombie_base_run_ad_v1 24', 'ai_zombie_base_ad_attack_v1 14', 'ai_zombie_base_death_v1 12'),
    'der2': ('c_zom_der_zombie_body3+c_zom_der_zombie_head3', .36, 'ai_zombie_base_walk_ad_v2 30', 'ai_zombie_base_run_ad_v1 24', 'ai_zombie_base_ad_attack_v1 14', 'ai_zombie_base_death_v2 12')}
LOOP = 'wr'                                                                    # these go round and round


def way(move):
    """how far (inches) the move carries the body, out of its first bone"""
    c = move[0].get('tag_origin', {})
    return float(np.linalg.norm([V.at(c[k], move[1]) - V.at(c[k], 0) for k in ('tx', 'ty') if k in c])) / 2.54


def step(parts, move, f, keep=1.0, small=None):
    """parts = [(folder, bones, meshes)], body first -> [(places in inches, normals, uv, faces, material, folder)] at frame f, standing on 0 0 0"""
    out, at = [], {}
    for k, (d, bones, meshes) in enumerate(parts):
        if not k:
            W = V.posed(bones, move[0], f, skip=('tag_origin',))                  # the way itself comes from the BO7 zombie
            at = {b[0]: w for b, w in zip(bones, W)}
        else:                                                                   # a head follows the body's bones of the same name
            W, L = [], V.posed(bones, move[0], f)
            for i, b in enumerate(bones):
                W.append(at[b[0]] if b[0] in at else W[b[1]] @ np.linalg.inv(L[b[1]]) @ L[i] if b[1] >= 0 else L[i])
        out += [(p / 2.54, n, u, fa, m, d) for p, n, u, fa, m in V.bent(bones, meshes, W)]
    return out


def load(dirs, keep=1.0):
    from bo3_weapon_pack import cast_of
    out = []
    for d in dirs:
        b, m = CH.read(cast_of(d))
        out.append((d, b, [V.fewer(x, keep) for x in m]))
    return out


def picture(parts, moves, path, size=300, colour=(176, 160, 132)):
    """every step from the side (a simple drawing, no game light)"""
    from PIL import Image, ImageDraw
    w = max(n for _m, n in moves.values())
    im = Image.new('RGB', (w * size // 2, len(moves) * size), (40, 44, 52))
    dr = ImageDraw.Draw(im)
    for r, (k, (mv, n)) in enumerate(moves.items()):
        for i in range(n):
            T = []
            for p, nn, _u, f, _m, _d in step(parts, mv, frame(k, mv, i, n)):
                q = p[f]
                s = .3 + .7 * np.clip(nn[f].mean(1) @ np.array([.3, -.8, .5]), 0, 1)
                x, y = (i + .5) * size / 2 + q[..., 0] * size / 95, (r + .95) * size - q[..., 2] * size / 85
                T += list(zip(q[..., 1].mean(1) * -1, np.stack([x, y], -1).reshape(-1, 6).tolist(), s))
            T.sort(key=lambda t: t[0])
            for _z, q, s in T:
                dr.polygon(q, fill=tuple(int(c * s) for c in colour))
        dr.text((4, r * size + 4), k, fill=(255, 255, 0))
    im.save(path)


def frame(k, mv, i, n):
    return mv[1] * i / n if k in LOOP else mv[1] * i / max(n - 1, 1)               # a round of steps must not show its first picture twice


def build(dirs, short, moves, out=OUT, keep=.4, cap=512, shown='', log=print):
    """moves = {letter: (move, how many steps)} -> folder of the zone"""
    folder = 'bw_walk_' + short
    C.check_folder_name(folder)
    work = os.path.join(out, '_work_' + folder)
    shutil.rmtree(work, ignore_errors=True)
    tex = os.path.join(work, 'textures')
    os.makedirs(tex)
    parts = load(dirs, keep)
    rows, refs, infos, notes, sides, facts = {}, {}, [], [], {}, {}
    for k, (mv, n) in moves.items():
        for i in range(n):
            surfs, v, t = [], 0, 0
            lo, hi = np.full(3, 1e9), np.full(3, -1e9)
            for p, nrm, uv, fa, mat, d in step(parts, mv, frame(k, mv, i, n)):
                own = C.material_name(folder, mat)
                if own not in rows:
                    if d not in sides:
                        sides[d] = G.Side(d)
                    b = G.best_material(sides[d], mat, own, tex, cap)
                    rows[own] = None if b is None else b[0]
                    if b is not None:
                        refs[own] = b[1]
                    if b is None or b[2]:
                        notes.append('%s: see-through, left out' % mat if b is None else b[2])
                if rows[own] is None or not len(fa):
                    continue
                p, nrm = np.asarray(p, np.float32), np.asarray(nrm, np.float32)
                faces, _n = C.orient_faces(p, nrm, fa)
                lo, hi = np.minimum(lo, p.min(0)), np.maximum(hi, p.max(0))
                for old, f in C.split_surface(len(p), faces):
                    surfs.append((p[old], nrm[old], np.asarray(uv)[old].astype(np.float32), f, own))
                    v, t = v + len(old), t + len(f)
            if not surfs:
                raise C.BadInput('nothing to see in ' + ', '.join(dirs))
            name = 'bw_w_%s_%s%d' % (short, k, i)
            cast = os.path.join(work, name + '.cast')
            C.write_cast(cast, name, surfs, {m: refs[m] for m in {s[4] for s in surfs}})
            infos.append({'name': name, 'source': os.path.basename(dirs[0]), 'cast': cast, 'radius': float(np.linalg.norm(np.maximum(abs(lo), abs(hi)))), 'placement': None,
                          'surfaces': len(surfs), 'verts': v, 'tris': t, 'turned': 0})
        facts[k] = {'steps': n, 'way': round(way(mv), 1), 'seconds': round(mv[1] / 30, 2)}
        log('%s: %d steps, %d triangles each, carries %.0f in %.1f s' % (k, n, infos[-1]['tris'], facts[k]['way'], facts[k]['seconds']))
    used = sorted(m for m in rows if rows[m])
    side = os.path.join(work, 'materials.json')
    with open(side, 'w', encoding='utf-8') as f:
        json.dump({'materials': [rows[k] for k in used]}, f, indent=1)
    zone, lk = 'kmod_' + folder, C.linker_exe()
    ff, _p = C.linker_build(lk, C.linker_profile(lk), zone, side, infos, os.path.join(work, 'build'), log)
    mod, _g = C.write_mod(out, folder, ff, zone, infos, {'gsc': 'none', 'name': 'Walking BO3 character: ' + (shown or short), 'author': 'Blackwing', 'source_label': "the owner's BO3 install (GrayWolf)"},
                          [n for n in notes if n], log=log)
    with open(os.path.join(mod, 'walker.json'), 'w', encoding='utf-8') as f:
        json.dump({'short': short, 'moves': facts}, f, indent=1)
    shutil.rmtree(work, ignore_errors=True)
    return mod


def args(k):
    """the command line of one of KINDS"""
    w = KINDS[k]
    return ['build', w[0], '--short', k, '--keep', str(w[1]), '--w', w[2], '--r', w[3], '--a', w[4], '--d', w[5]]


def main(a=None):
    import bo3_fetch as F
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('do', choices=('build', 'look', 'moves'))
    ap.add_argument('what')
    ap.add_argument('--short', default='one')
    ap.add_argument('--out', default=OUT)
    ap.add_argument('--keep', type=float, default=.4, help='part of the triangles that stays')
    ap.add_argument('--picture', default='steps.png')
    for k, (m, n) in MOVES.items():
        ap.add_argument('--' + k, default='%s %d' % (m, n), help='move and steps for ' + {'w': 'walking', 'r': 'running', 'a': 'hitting', 'd': 'dying'}[k])
    o = ap.parse_args(a)
    s = F.Source()
    try:
        if o.do == 'moves':
            print('\n'.join(sorted({i['name'] for i in s.rows('graywolf_find_assets', kinds=['anim'], contains=[o.what])})))
            return 0
        dirs = s.get('character', o.what)
        mv = {}
        for k in MOVES:
            m, n = getattr(o, k).split()
            mv[k] = (V.curves(s.move(m)), int(n))
    finally:
        s.close()
    if o.do == 'look':
        picture(load(dirs, o.keep), mv, o.picture)
        print({k: (way(m), m[1], n) for k, (m, n) in mv.items()})
    else:
        print(build(dirs, o.short, mv, o.out, o.keep))
    return 0


if __name__ == '__main__':
    sys.exit(main())
