"""mk_hy.py: make_harvest.py and make_yule.py = make_world.py for Harvest Feast and Yuletide Market (their own levels are switched off in the game)."""
import re
base = open('make_world.py', encoding='utf-8').read()
for name, level, packs, key, pre, title in (
    ('harvest', 'bw_own_level_harvest', "'bw_own_harvest_feast_00', 'bw_own_harvest_feast_sky', 'bw_own_harvest_feast_things', 'bw_own_guns_6',", 'own_zm_harvest_feast', 'harvest', 'Harvest Feast'),
    ('yule', 'bw_own_level_yule', "'bw_own_yule_market_p0', 'bw_own_yule_market_things',", 'own_zm_yule_market', 'yule', 'Yuletide Market')):
    s = base
    def cut(a, b, new):
        global s
        i, j = s.index(a), s.index(b); s = s[:i] + new + s[j:]
    cut("LEVEL = 'bw_own_level_ttcc_world'", "SKIP = {", """LEVEL = '%s'
MODS = [LEVEL, %s 'bw_own_guns_7', 'bw_own_guns_8', 'bw_box_bo3', 'bw_box_light', 'blackwing_own_maps', 'blackwing_bo3guns', 'bw_guns_hud', 'bw_zombie_walk']
SOUNDS = ['bw_box', 'bw_guns']
STORE = ['blackwing_gun_moves']
""" % (level, packs))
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
  - NOT TESTED. This package has never been installed or played, on any PC.

Do not post this zip anywhere public: it holds Black Ops' own files.
'''

FEEDBACK = '''@T, version {ver}. What broke, and where:
'''


""".replace('@T', title))
    # the box pack of this copy serves this level too; a level that is off in the maker's game is fine, INSTALL switches it on
    a = "    for s in SOUNDS:\n        shutil.copytree"
    assert s.count(a) == 1
    s = s.replace(a, """    lv = json.loads(read(os.path.join(mods, LEVEL, 'mod.json')))['own_map']['name']
    bm = os.path.join(mods, 'bw_box_bo3', 'mod.json'); j = json.loads(read(bm)); j['zone_maps'] = [lv]; O.put(bm, json.dumps(j, indent=1))
""" + a)
    a = "if enabled.get(m) is not True:"
    assert s.count(a) == 1
    s = s.replace(a, "if enabled.get(m) is not True and m != LEVEL:")
    for a, b in [('own_zm_ttcc_full_map', key), ('bw_own_zm_ttcc_full_map_', 'bw_own_zm_%s' % pre), ("'Big_Toontown_BO7_", "'%s_BO7_" % title.replace(' ', '_')),
                 ('only Toontown, for friends', 'only %s, for friends' % title), ('toontown_world_share', 'harvest_yule_share')]:
        s = s.replace(a, b)
    s = s.replace('Toontown', title)
    open('make_%s.py' % name, 'w', encoding='utf-8').write(s)
