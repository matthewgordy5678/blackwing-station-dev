r"""bo3_zone_merge.py (12-04): puts several small zones of ours into ONE zone, because every zone costs the same memory in BO7, full or nearly empty.

Why: one linker zone always takes 0.39 GB (five fixed blocks in its header, the same for a 3 MB and a 160 MB file). Kino with 16 zones stopped BO7 while loading when Windows
had no memory left: black screen, "unexpectedly stopped working", no line in crash.txt (live 12-04). A friend with 32 GB had the same with two maps.

How: the builders make everything as always, only the last step (the linker) is kept back, then all their models and materials go through the linker together.
The models keep their names, so no script changes. The single zones stay on the disk as they are; recipe['merged'] says which zone takes their place.

  py -3.12 tools\bo3_own_map.py zm_theater --step merge         the outside pieces and the sky of a map -> <map>_out
  py -3.12 tools\bo3_zone_merge.py guns zm_theater              only the BO3 guns of this map -> bw_own_theater_guns
  py -3.12 tools\bo3_zone_merge.py walkers der                  the walking zombies of bo3_walker.KINDS -> bw_walk_der
OFFLINE tool. Only writes into --out, never into the game."""
import json, os, shutil, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import custom_ff_core as C
MOST = 230 * 2 ** 20                                                            # the fullest zone that ran live had 250 MB
POINTS = 8.1e6                                                                  # Kino with 8.0 million points played live, with 10.5 million BO7 went back to the lobby (12-04)
THIN = .35, ((.3, .7), (.2, .35))                                               # the guns of a map: walls and box, (hands, gun) while still, in the shot and reload
LIGHT_ZOMBIES = .2                                                              # live 12-04: .6 made their clothes glow like neon and their white parts burn out
LIGHT = .3                                                                      # how much lamp light guns and zombies bring along in a converted map
SMALL = 70 * 2 ** 20                                                            # a zone under this is worth merging


class Kept(Exception):
    """everything is ready for the linker"""


def catch(make):
    """make() builds one zone -> (its models, its material rows, its work folder); the linker does not run"""
    was = C.linker_build

    def stop(linker, profile, zone, side, infos, build, log=print):
        e = Kept()
        e.got = (infos, side, os.path.dirname(build))
        raise e
    C.linker_build = stop
    try:
        make()
    except Kept as e:
        infos, side, work = e.got
        with open(side, encoding='utf-8') as f:
            return infos, json.load(f)['materials'], work
    finally:
        C.linker_build = was
    raise RuntimeError('this builder did not come to the linker')


def shines(rows, tex, light, cap=256):
    """guns and zombies only get BO7's own lamps of the place they are in, a converted map has its light in its pictures: in there they were black (live 12-04).
    So every material also shows its own colour, as if a lamp of this strength stood there. -> the names"""
    from PIL import Image
    import bo3_map_room_to_ff as R
    names = set()
    for r in rows:
        if 'emissive' in r:
            continue
        with Image.open(r['albedo']['path']) as im:
            e = os.path.join(tex, r['name'] + '_emi.png')
            R.glow_picture(im, (light,) * 3, cap).save(e, compress_level=1)
        r['emissive'] = {'path': e}
        names.add(r['name'])
    return names


def merge(makes, folder, out, shown, maps=(), log=print, light=0.0, glow=.01):
    """makes = [function that builds one zone] -> the folder of the one zone with all of them. light = see shines(), glow = the same number as the map's"""
    C.check_folder_name(folder)
    infos, rows, works, names = [], [], [], set()
    for m in makes:
        i, r, w = catch(m)
        infos += i
        works.append(w)
        for x in r:
            k = json.dumps(x, sort_keys=True)
            if k not in names:
                names.add(k)
                rows.append(x)
    twice = {i['name'] for i in infos if sum(q['name'] == i['name'] for q in infos) > 1}
    if twice:
        raise RuntimeError('two models with one name: ' + ', '.join(sorted(twice)))
    work = os.path.join(out, '_work_' + folder)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    lit = shines(rows, work, light) if light else ()
    side = os.path.join(work, 'materials.json')
    with open(side, 'w', encoding='utf-8') as f:
        json.dump({'materials': rows}, f, indent=1)
    zone, lk = 'kmod_' + folder, C.linker_exe()
    log('one zone out of %d: %d models, %d materials' % (len(makes), len(infos), len(rows)))
    was = C.MATERIAL_PATCH
    if lit:
        C.MATERIAL_PATCH = C.glow_strength(glow, lambda n: n in lit)
    try:
        ff, _p = C.linker_build(lk, C.linker_profile(lk), zone, side, infos, os.path.join(work, 'build'), lambda *a: None)
    finally:
        C.MATERIAL_PATCH = was
    mod, _g = C.write_mod(out, folder, ff, zone, infos, {'gsc': 'none', 'name': shown, 'author': 'Blackwing', 'source_label': "the owner's BO3 install (GrayWolf)"}, [], log=log)
    if maps:
        p = os.path.join(mod, 'mod.json')
        with open(p, encoding='utf-8') as f:
            j = json.load(f)
        j['zone_maps'] = list(maps)
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(j, f, indent=4)
    for w in works + [work]:
        shutil.rmtree(w, ignore_errors=True)
    return mod


def points(folders, out):
    """how many points these zones have; more than POINTS is not proven to load"""
    n = 0
    for f in folders:
        p = os.path.join(out, f, 'bw_models.json')
        if os.path.isfile(p):
            with open(p, encoding='utf-8') as h:
                n += sum(m.get('verts', 0) for m in json.load(h)['models'])
    return n


def ff(out, folder):
    p = os.path.join(out, folder, 'mod.ff')
    return os.path.getsize(p) if os.path.isfile(p) else 0


def plan(sizes, most=MOST, small=SMALL):
    """{zone: bytes} -> the zones that go into one, the smallest first"""
    got, n = [], 0
    for k, v in sorted(sizes.items(), key=lambda x: x[1]):
        if 0 < v < small and n + v <= most:
            got.append(k)
            n += v
    return got if len(got) > 1 else []


def instead(r, folders):
    """the zones a map needs, the merged one in place of the single ones"""
    m = r.get('merged') or {}
    return list(dict.fromkeys(m.get(f, f) for f in folders))


def guns_folder(m):
    return 'bw_own_' + m.replace('zm_', '') + '_guns'


def guns(m, out, log=print):
    """only the BO3 guns a map has (start, walls, box) in one zone"""
    import bo3_own_map_script as X, bo3_weapon_pack as W
    with open(os.path.join(out, '_own', m, 'recipe.json'), encoding='utf-8') as f:
        ks = X.guns_of(m, json.load(f))
    makes = []
    for p, g in W.PACKS.items():
        o = [k for k in ks if k in g]
        if o:
            makes.append(lambda p=p, o=o: W.build(p, out, 'bw_g4_' + p, only=o, log=log, thin=THIN))
    log('%s: %d guns %s' % (m, len(ks), ' '.join(ks)))
    return merge(makes, guns_folder(m), out, 'BO3 guns of this map', ('zm_sat_firefly',), log, LIGHT)


def walkers(key, out, log=print):
    import bo3_walker as K
    ks = [k for k in K.KINDS if k.startswith(key)]
    if len(ks) < 2:
        raise SystemExit('nothing to put together for ' + key)
    makes = [lambda k=k: K.main(K.args(k) + ['--out', out]) for k in ks]
    facts = {}
    for k in ks:
        with open(os.path.join(out, 'bw_walk_' + k, 'walker.json'), encoding='utf-8') as f:
            facts[k] = json.load(f)
    old = {k: os.path.join(out, 'bw_walk_' + k, 'walker.json') for k in ks}
    mod = merge(makes, 'bw_walk_' + key, out, 'Walking BO3 zombies', ('zm_sat_firefly',), log, LIGHT_ZOMBIES)
    with open(os.path.join(mod, 'walkers.json'), 'w', encoding='utf-8') as f:
        json.dump({k: facts[k] for k in old}, f, indent=1)
    return mod


if __name__ == '__main__':
    if len(sys.argv) < 3 or sys.argv[1] not in ('walkers', 'guns'):
        sys.exit(__doc__)
    print({'walkers': walkers, 'guns': guns}[sys.argv[1]](sys.argv[2], r'E:\zm_bo7_custom_ff'))
