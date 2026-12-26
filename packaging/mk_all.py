"""mk_all.py: make_<map>.py for The Giant, Kino, Mustafar and Blackwing Station, from make_world.py. Packs = the ones that serve the level."""
import glob, json, os
M = 'C:/BO7 Kronos/cod25/kronos/mods'; S = '../levels_served_1225/mods'
on = json.load(open(M + '/../mods.json', encoding='utf-8-sig'))['enabled']
base = open('make_world.py', encoding='utf-8').read()
COMMON = ['bw_box_bo3', 'bw_box_light', 'blackwing_own_maps', 'blackwing_bo3guns', 'bw_guns_hud', 'bw_zombie_walk']
for name, level, key, title in (('giant', 'bw_own_level_factory', 'factory', 'The Giant'), ('kino', 'bw_own_level_theater', 'theater', 'Kino der Toten'),
                                ('mustafar', 'bw_own_level_mustafar', 'battlefront_mustafar', 'Mustafar'), ('station', 'bw_own_level_station', 'battlefront_outbreak', 'Blackwing Station')):
    lv = json.load(open('%s/%s/mod.json' % (M, level), encoding='utf-8-sig'))['own_map']['name']
    packs = set()
    for f in glob.glob(M + '/*/mod.json') + glob.glob(S + '/*/mod.json'):
        if lv in (json.load(open(f, encoding='utf-8-sig')).get('zone_maps') or []):
            packs.add(os.path.basename(os.path.dirname(f)))
    mods = [level] + sorted(p for p in packs if on.get(p) and p not in COMMON) + [c for c in COMMON if on.get(c)]
    sounds = ['bw_box', 'bw_guns'] + [s for s in ('bw_vo_b1_droid', 'bw_vo_super_droid', 'bw_vo_droideka') if name in ('station', 'mustafar') and os.path.isdir(M + '/../Assets/Audio/' + s)]
    print(name, lv, len(mods), mods)
    s = base
    def cut(a, b, new):
        global s
        i, j = s.index(a), s.index(b); s = s[:i] + new + s[j:]
    cut("LEVEL = 'bw_own_level_ttcc_world'", "SKIP = {", "LEVEL = %r\nMODS = %r\nSOUNDS = %r\nSTORE = ['blackwing_gun_moves']\n" % (level, mods, sounds))
    cut("README = '''", "def read(p):", """README = '''@T in Black Ops 7 (Kronos) - private, for friends only
Version: {ver}

NEEDS
  - Black Ops 7 with Kronos (made with v1.43)
  - The mod "Stock Mod Zones" {smz} or newer (made by someone else, not in this zip)
  - {gb} GB free disk space, and about {mem} GB of memory for BO7 (an estimate)

INSTALL
  1. Extract the zip. 2. Close BO7 and KronosLauncher. 3. Double-click INSTALL and wait for the green READY.

PLAY
  Zombies > Select Match > CUSTOM MAPS > @T. Private match only.

TAKE IT OUT
  Close BO7 and the launcher, double-click REMOVE. Keep this folder until then.

WHAT TO KNOW
  - This PACKAGE has never been installed or played.

Do not post this zip anywhere public: it holds other games' own files.
'''

FEEDBACK = '''@T, version {ver}. What broke, and where:
'''


""".replace('@T', title))
    a = "    for s in SOUNDS:\n        shutil.copytree"; assert s.count(a) == 1
    s = s.replace(a, """    lv = json.loads(read(os.path.join(mods, LEVEL, 'mod.json')))['own_map']['name']
    for m in MODS:          # a pack of this copy that is set to other maps only serves this level
        mj = os.path.join(mods, m, 'mod.json'); j = json.loads(read(mj))
        if j.get('zone_maps') and lv not in j['zone_maps']:
            j['zone_maps'] = [lv]; O.put(mj, json.dumps(j, indent=1))
""" + a)
    a = "if enabled.get(m) is not True:"; assert s.count(a) == 1
    s = s.replace(a, "if enabled.get(m) is not True and m != LEVEL:")
    for a, b in [('own_zm_ttcc_full_map', 'own_zm_' + key), ('bw_own_zm_ttcc_full_map_', 'bw_own_zm_%s_' % key), ("'Big_Toontown_BO7_", "'%s_BO7_" % title.replace(' ', '_')),
                 ('only Toontown, for friends', 'only %s, for friends' % title), ('toontown_world_share', 'all_maps_share')]:
        s = s.replace(a, b)
    s = s.replace('Toontown', title)
    open('make_%s.py' % name, 'w', encoding='utf-8').write(s)
