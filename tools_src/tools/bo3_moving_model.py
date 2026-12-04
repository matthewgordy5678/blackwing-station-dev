r"""bo3_moving_model.py (12-04): an ORIGINAL BO3 model with its OWN bones and its OWN moves -> one BO7 zone. Characters, zombies, bosses, props that move.

  py -3.12 tools\bo3_moving_model.py --folder bw_mv_zombie --model bw_mv_zombie c_zom_der_zombie_body1 c_zom_der_zombie_head1 --moves ai_zombie_base_walk_ad_v1 ai_zombie_attack_v1

Out: <out>\<folder>\mod.ff and moves.json (the name of every move, for the script). EXPERIMENT: the linker writes native BO7 moves, BO7 has not shown one yet.
Other tools (bo3_character_to_ff.py) hang a character on BO7's bones instead, for BO7's own moves. Never starts the game, never installs."""
import argparse, json, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bo3_character_to_ff as B
import bo3_gun_to_ff as G
import custom_ff_core as C


def put_moves(project, cast, files, build, zone, log=print):
    """the moves go into the finished project -> (ff, [{name, hash, frames, rate}])"""
    d = os.path.join(build, 'moves_in')
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    for f in files:
        shutil.copy2(f, d)
    C.run_linker(C.linker_exe(), 'p05_moves', ['compile-bo7-animation', '--input', d, '--model', cast, '--project', project, '--scale', '%.8f' % B.CM], build, log)
    o = os.path.join(build, 'p05_moves')
    with open(os.path.join(o, 'native-animation-report.json'), encoding='utf-8') as f:
        a = json.load(f)['animations']
    for x in a:
        log('  move %s: %d frames, %d bones, left out: %s' % (x['name'], x['frames'], x['bones'], ', '.join(x['excludedBones'][:6]) or 'none'))
    return os.path.join(o, 'fastfiles', zone + '.ff'), [{k: x[k] for k in ('name', 'hash', 'frames', 'rate', 'looping')} for x in a]


def build(srcs, moves, folder, model, out, shown=None, log=print):
    work = os.path.join(out, '_work_' + folder)
    os.makedirs(work, exist_ok=True)
    sk = os.path.join(out, '_work_' + folder + '_bones.json')
    n = len(B.make_skeleton(G.read(srcs[0])[0], sk))                              # its own bones: every move fits without any change
    if n > 255:
        raise C.BadInput('%d bones are too many' % n)
    cast = B.build(srcs, folder, model, out, shown, sk, linker=False, log=log)
    info = {'name': model, 'source': ' + '.join(os.path.basename(s) for s in srcs), 'cast': cast, 'radius': 80.0, 'placement': None, 'surfaces': 0, 'verts': 0, 'tris': 0, 'turned': 0}
    zone, lk, b = 'kmod_' + folder, C.linker_exe(), os.path.join(work, 'build')
    _ff, p = C.linker_build(lk, C.linker_profile(lk), zone, os.path.join(work, 'materials.json'), [info], b, log)
    ff, got = put_moves(p, cast, moves, b, zone, log)
    mod, _g = C.write_mod(out, folder, ff, zone, [info], {'gsc': 'none', 'name': shown or folder, 'author': 'Blackwing', 'source_label': "the owner's BO3 install (GrayWolf)"}, [], log=log)
    with open(os.path.join(mod, 'moves.json'), 'w', encoding='utf-8') as f:
        json.dump({'model': model, 'moves': got}, f, indent=1)
    return mod, got


if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('src', nargs='+', help='BO3 model names, body first'); a.add_argument('--moves', nargs='+', required=True)
    a.add_argument('--folder', required=True); a.add_argument('--model'); a.add_argument('--out', default=r'E:\zm_bo7_custom_ff')
    o = a.parse_args()
    import bo3_fetch
    s = bo3_fetch.Source()
    try:
        srcs, mv = [s.model(x) for x in o.src], [s.move(x) for x in o.moves]
    finally:
        s.close()
    print(*build(srcs, mv, o.folder, o.model or o.folder, o.out))
