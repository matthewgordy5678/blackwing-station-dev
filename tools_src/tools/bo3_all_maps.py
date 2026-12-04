r"""bo3_all_maps.py (12-04): ALL original Black Ops III maps -> export, plan and pieces for BO7, one after the other. Can be stopped and started again.

  py -3.12 tools\bo3_all_maps.py list                    every map of the owner's BO3 and how far it is
  py -3.12 tools\bo3_all_maps.py export zm               all Zombies maps out of BO3 (GrayWolf), then the plan of each
  py -3.12 tools\bo3_all_maps.py build  zm [--most 400]  builds the missing pieces: first the start area of every map, then the rest
  groups: zm (Zombies), mp (multiplayer), cp (campaign), or one map name

LOOK ONLY: the pieces have the original shapes and pictures, but no solid walls, no zombie paths, no light and no Easter eggs. They are not a playable
map by themselves. Only reads BO3, never starts a game, never installs. Stops when the disk has less than --keep GB left."""
import argparse, json, os, re, shutil, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo3_fetch as F
import bo3_whole_map_to_ff as W
NAMES = {'zm_zod': 'Shadows of Evil', 'zm_factory': 'The Giant', 'zm_castle': 'Der Eisendrache', 'zm_island': 'Zetsubou No Shima', 'zm_stalingrad': 'Gorod Krovi',
         'zm_genesis': 'Revelations', 'zm_prototype': 'Nacht der Untoten', 'zm_asylum': 'Verruckt', 'zm_sumpf': 'Shi No Numa', 'zm_theater': 'Kino der Toten',
         'zm_cosmodrome': 'Ascension', 'zm_temple': 'Shangri-La', 'zm_moon': 'Moon', 'zm_tomb': 'Origins'}
MAP = re.compile(r'^zone[\\/]((zm|mp|cp)_[a-z0-9_]+)\.ff$', re.I)
NOT = re.compile(r'patch|common|_mod$|_sh$|_load|_ui|_sound|_fx$', re.I)
OLD = {'zm_theater': 'bo3_kino_map', 'zm_zod': 'bo3_zod_map'}


def maps(src):
    """{map: size in bytes} of the game's own maps"""
    out = {}
    for i in src.rows('graywolf_list_zones'):
        m = MAP.match(i['zone'])
        if m and not NOT.search(m[1]):
            out[m[1].lower()] = int(i.get('bytes') or i.get('size') or i.get('zone_bytes') or 0)
    return out


def glb_of(src_out, name):
    for d in (OLD.get(name), 'bo3_map_' + name):
        p = os.path.join(src_out, d, 'bo3', 'maps', name + '.glb') if d else ''
        if os.path.isfile(p):
            return p


def folder(name):
    return {'zm_theater': 'bw_kino', 'zm_zod': 'bw_zod'}.get(name, 'bw_' + name)


def plan_of(out, name):
    p = os.path.join(out, '_map_' + folder(name), 'plan.json')
    if os.path.isfile(p):
        with open(p, encoding='utf-8') as f:
            return json.load(f)


def built(out, p):
    return sum(os.path.isfile(os.path.join(out, '_map_' + p['folder'], r['folder'] + '.done')) and os.path.isfile(os.path.join(out, r['folder'], 'mod.ff'))
               for r in p['pieces'])


def free_gb(path):
    return shutil.disk_usage(os.path.splitdrive(os.path.abspath(path))[0] + os.sep).free / 1e9


def order(p, glb):
    """the piece of the player start first, then the ones with the most used places"""
    s = [[float(x) for x in e['origin'].split()] for e in W.entities(os.path.splitext(glb)[0] + '.map_ents')
         if 'origin' in e and re.search(r'^initial_spawn|info_player_start|^mp_.*spawn', e.get('targetname', '') + ' ' + e.get('classname', ''))]
    inside = lambda r: sum(all(r['box'][k] <= q[k] < r['box'][k + 3] for k in range(3)) for q in s)
    return [r['id'] for r in sorted(p['pieces'], key=lambda r: (-inside(r), -r['used_places']))]


def say(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def export(names, out, keep):
    import prop_match
    bad = []
    for n in names:
        if free_gb(prop_match.GW_OUT) < keep:
            say('STOP: less than %d GB left' % keep)
            return bad + [n]
        try:
            glb = glb_of(prop_match.GW_OUT, n)
            if not glb:
                say('export', n, NAMES.get(n, ''))
                s = F.Source()                                                # a new GrayWolf for each map: its memory is free again after it
                try:
                    glb = s.map(n)
                finally:
                    s.close()
            if not plan_of(out, n):
                p = W.plan(glb, folder(n), most=15, log=lambda *a: None)
                W.save(p, os.path.join(out, '_map_' + p['folder']))
            p = plan_of(out, n)
            say('%s: %.1f GB, %d pieces' % (n, os.path.getsize(glb) / 1e9, len(p['pieces'])))
        except Exception as e:                                                # noqa: BLE001 - one bad map must not stop the rest
            say(n, 'FAILED', repr(e)[:300])
            bad.append(n)
    return bad


def build(names, out, most, keep):
    import prop_match
    todo = []
    for n in names:
        p, glb = plan_of(out, n), glb_of(prop_match.GW_OUT, n)
        if p and glb:
            todo += [(i, n, glb, k) for i, k in enumerate(order(p, glb))]
    made = 0
    for _i, n, glb, k in sorted(todo, key=lambda x: (x[0], names.index(x[1]))):
        if made >= most or free_gb(out) < keep:
            say('STOP: %d pieces made, %.0f GB left' % (made, free_gb(out)))
            return made
        p = plan_of(out, n)
        r = next(r for r in p['pieces'] if r['id'] == k)
        if os.path.isfile(os.path.join(out, '_map_' + p['folder'], r['folder'] + '.done')) and os.path.isfile(os.path.join(out, r['folder'], 'mod.ff')):
            continue
        t = time.time()
        bad = W.build(glb, p, out, {k}, log=lambda *a: None)
        shutil.rmtree(os.path.join(out, '_work_' + r['folder']), ignore_errors=True)      # our own pictures and steps, made again when needed
        made += 1
        say('%s piece %d %s (%d s), %d of %d of this map' % (n, k, 'FAILED' if bad else 'ok', time.time() - t, built(out, p), len(p['pieces'])))
    say('nothing left to build')
    return 0


def main(a=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('what', choices=('list', 'export', 'build'))
    ap.add_argument('which', nargs='?', default='')
    ap.add_argument('--out', default=r'E:\zm_bo7_custom_ff')
    ap.add_argument('--most', type=int, default=10000, help='stop after so many pieces')
    ap.add_argument('--keep', type=int, default=60, help='GB that stay free on the disk')
    o = ap.parse_args(a)
    s = F.Source()
    try:
        all_, gw = maps(s), s.out
    finally:
        s.close()
    key = lambda n: (list(NAMES).index(n) if n in NAMES else 99, all_[n])
    names = sorted((n for n in all_ if n == o.which or n.startswith((o.which or '') + '_') or not o.which), key=key)
    if not names:
        print('BO3 has no such map:', o.which)
        return 1
    if o.what == 'list':
        for n in names:
            p = plan_of(o.out, n)
            print('%-28s %-20s %s' % (n, NAMES.get(n, ''), 'not exported' if not glb_of(gw, n) else 'exported, no plan' if not p else '%d of %d pieces built' % (built(o.out, p), len(p['pieces']))))
        return 0
    if o.what == 'export':
        bad = export(names, o.out, o.keep)
        print('failed:', bad or 'none')
        return 1 if bad else 0
    build(names, o.out, o.most, o.keep)
    return 0


if __name__ == '__main__':
    sys.exit(main())
