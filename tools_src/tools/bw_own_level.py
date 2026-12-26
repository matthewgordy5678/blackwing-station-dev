"""bw_own_level.py: a level of its own for one of our maps: no BO7 map under it, its floor inside. Files only; writes nothing outside of the folder it is given, starts nothing.

   make(map id, own name, title, floor pack, start places, folder [, source=...]) -> report          for One-Click and the Map Studio
   py -3.12 -B bw_own_level.py <map id> <own name> <title> <floor pack .ff> <start places .json> <new folder>

   recipe (12-24): the finished level gets the make-up of a map that is released on its own name (own_level/recipe.py), needs Stock Mod Zones 4.11 or newer (4.51 is in)
   parts([own names], finished parts pack, new folder) -> report    OLD WAY, not needed with the recipe: the 20 small parts BO7's Zombies maps carry under their own name

own name      zm_bw_..., must stand in the list of maps (host_map_registry.json) without a conflict
floor pack    the finished mod.ff with the boxes of the map, places of the world (bw_host_<short>_floor); any number of squares
start places  [(x, y, z), ...] of the world, a step above the floor
folder        new; gets level/ (the mod folder: map/ with five files, mod.json) and report.json. The empty level is kept beside it in <folder>_empty

report: ok, own_name, squares, files {path: sha256}, warnings [text], reason (text when not ok), plate (where BO7 makes a zombie, for the script), plus the details.
It never raises for a map it can not do: One-Click then takes a BO7 map as the host and says why. Nacht built like this loaded in BO7 on 12-24 17:50."""
import json, os, sys, traceback
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.join(HERE, 'own_level') not in sys.path: sys.path.insert(0, os.path.join(HERE, 'own_level'))


NIGHT = ('zm_prototype', 'zm_factory', 'zm_theater', 'zm_yule_market')   # night maps; every other map: the same light without the blue


def by_recipe(folder, own_name, script=None, look='plain'):
    """folder/level gets the make-up of a released own map; the first form stays beside it as level_first. -> the check's report"""
    import _place, one_script, recipe, bw_own_level_check as C
    os.rename(folder + '/level', folder + '/level_first')
    recipe.build(folder + '/level_first', folder + '/level', own_name, script or one_script.compiled(own_name, folder + '/script', _place.TOOLS))
    light(folder + '/level', own_name, look)
    return C.check(folder + '/level', C.reader())


def light(level, own_name, look='plain'):
    """the studio's floodlight, its 40 light points, its reflection and the green sky down to the light that was good on Nacht (level_light.py; b21, played 12-25, 21 rounds without a white flash),
    and the file for the eye that belongs to it: without that file the map is a white screen (12-24 17:50)"""
    import shutil, _place, level_light as LL, sun as S
    p = '%s/map/%s.ff' % (level, own_name)
    if S.read(*S.R.opened(p)[2:])['strength'] > 5:
        k = '%s_studio_sun/%s.ff' % (level, own_name)            # the file before stays there
        os.makedirs(os.path.dirname(k)); os.replace(p, k); LL.change(k, p, look)
    shutil.copyfile(os.path.join(os.path.dirname(os.path.abspath(LL.__file__)), 'pbg_exposure.txt'), level + '/pbg_exposure.txt')


def make(map_id, own_name, title, floor_pack, start_places, folder, empty=None, script=None):
    r = dict(ok=False, own_name=own_name, map=map_id, squares=[], files={}, warnings=[], reason=None, level='offline only, never loaded in BO7')
    folder = os.path.abspath(folder).replace(os.sep, '/'); mine = not os.path.exists(folder)
    try:
        if not mine: raise SystemExit('the folder is there already: ' + folder)
        if not os.path.isfile(floor_pack): raise SystemExit('no floor pack: %s' % floor_pack)
        if not start_places: raise SystemExit('the map has no start places')
        import own_level as O, contextlib, io
        said = io.StringIO()
        with contextlib.redirect_stdout(said):               # the steps talk a lot; the report says the same
            d = O.main(map_id, own_name, title, floor_pack.replace(os.sep, '/'), start_places, folder, empty and empty.replace(os.sep, '/'))
        r.update(d); r.update(own_name=own_name, map=map_id, ok=not d['bad'], reason='; '.join(d['bad']) or None)
        import floor_list
        with contextlib.redirect_stdout(said): bad = floor_list.main('%s/level/map/%s.ff' % (folder, own_name), [])
        if bad: r.update(ok=False, reason='the list of floors does not fit: ' + said.getvalue()[-300:])
        if r['ok']:
            k = by_recipe(folder, own_name, script, 'night' if map_id in NIGHT else 'plain'); r['recipe'] = k
            if k['verdict'] != 'PASS': r.update(ok=False, reason='the level is not built like a released one: ' + '; '.join(x for v in k['faults'].values() for x in v)[:400])
            import hashlib
            r['files'] = {'level/' + q: hashlib.sha256(open(folder + '/level/' + q, 'rb').read()).hexdigest() for q in ['mod.json', 'pbg_exposure.txt', *('map/' + m for m in sorted(os.listdir(folder + '/level/map')))]}
        if len(d['squares']) > 1: r['warnings'].append('%d floor squares: the level got more floor files than the empty one had. Never tried in BO7.' % len(d['squares']))
        r['warnings'].append('Light as on Nacht (played 12-25). What shines by its own glow, like a sky picture or lava, can look dark in it.')
    except (SystemExit, Exception) as e:                      # noqa: a map we can not do is an answer, not a crash
        r['reason'] = str(e) or type(e).__name__; r['ok'] = False
        if not isinstance(e, SystemExit): r['trace'] = traceback.format_exc()[-1500:]
    if mine and os.path.isdir(folder):                       # never into a folder that was there before
        with open(folder + '/report.json', 'w', encoding='utf-8') as f: json.dump(r, f, indent=1)
    return r



def parts(names, base, folder, less=None):
    """the parts pack (bw_zm_map_parts) with the 20 small parts for every map name in `names` -> report like make(). base = the finished parts pack, only read; folder = new.
    Parts that are in it already stay. less = {map name: [numbers of text lists BO7 has itself for it]} (Raid: 0x7c5672d54c75a7fd)"""
    r = dict(ok=False, names=list(names), reason=None, level='offline only, never loaded in BO7'); folder = os.path.abspath(folder).replace(os.sep, '/')
    try:
        import map_parts
        r.update(map_parts.make(names, os.path.abspath(base).replace(os.sep, '/'), folder, less)); r['ok'] = True
        with open(folder + '/names.json', 'w', encoding='utf-8') as f: json.dump({**r, 'bad': [], 'result': 'PASS'}, f, indent=1)
    except (SystemExit, Exception) as e:                      # noqa: an answer, not a crash
        r['reason'] = str(e) or type(e).__name__
        if not isinstance(e, SystemExit): r['trace'] = traceback.format_exc()[-1500:]
    return r

if __name__ == '__main__':
    if len(sys.argv) != 7: sys.exit(__doc__)
    a = sys.argv[1:]
    with open(a[4], encoding='utf-8') as f: starts = json.load(f)
    R = make(*a[:4], starts, a[5]); print(json.dumps({k: v for k, v in R.items() if k != 'files'}, indent=1)); sys.exit(0 if R['ok'] else 1)
