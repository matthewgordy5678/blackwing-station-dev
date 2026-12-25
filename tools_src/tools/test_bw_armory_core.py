"""Tests of the Armory on a small fake game folder. Never touches the real one.   py -3.12 -B test_bw_armory_core.py"""
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bw_armory_core as A  # noqa: E402
import kronos_merge_core as K  # noqa: E402

GSC = '''// hand-made fix, must stay
bw_rg_add(key, nam, knd, num, snd, fxk)
{
    level.x = key;
}

bw_rg_list()
{
    bw_rg_names();
%s}

bw_after()
{
    // hand-made fix two
}

// BW_PICK_CODES begin
bw_rg_pcodes()
{
    level.bw_rg_pc = [];
    level.bw_rg_pc[1] = "aa";
}
// BW_PICK_CODES end
'''
LUA = '''-- page
do
  local GUNS = {
%s  }
  local TITLE = { own = "X", }
  local CODES = {
    aa = 1,
  }
  return GUNS
end
'''


def put(root, files):
    for n, d in files.items():
        p = os.path.join(root, n)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f:
            f.write(d if isinstance(d, bytes) else d.encode())


def pack(folder, guns, maps=None, body='', fx=False, hands=True, light=None):
    ms = [{'name': 'bw_g_' + k, 'verts': v} for k, v in guns.items()] + [{'name': 'bw_v_' + k, 'verts': 10} for k in guns if hands] + [{'name': 'bw_fx_air_1', 'verts': 1}] * fx
    j = {'name': folder, 'requires': ['stock_mod_zones']}
    if maps:
        j['zone_maps'] = maps
    return {**({} if light is None else {folder + '/custom_ff_maker.json': json.dumps({'light': light})}), folder + '/mod.json': json.dumps(j), folder + '/mod.ff': 'kmod_%s|%s' % (folder, body), folder + '/bw_models.json': json.dumps({'models': ms})}


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix='armory_', dir=os.environ.get('BW_TEST_TMP') or None)
        self.busy = ''
        self.root = self.t + '/BO7'
        self.mods = self.root + '/cod25/kronos/mods'
        self.built = self.t + '/built'
        ks = [('aa', 'smg'), ('aa2', 'smg'), ('bb', 'ar'), ('cc', 'pistol'), ('dd', 'ar')]
        g = ''.join('    bw_rg_add("%s", "Gun %s", "k", "600 30 240 25 1 3 70 12 60 4 20", "f", "p");\n    bw_rg_view("%s", "a f r 1 2 3 y 0 0");\n    bw_rg_upg("%s", "Up", "1 2 3 p");\n' % (k, k, k, k) for k, _t in ks)
        page = ''.join('    { "%s", "%s", "Gun %s", "Text." },\n' % (k, t, k) for k, t in ks)
        put(self.mods, {'blackwing_bo3guns/mod.json': '{"name":"g"}', 'blackwing_bo3guns/scripts/zm_blackwing_bo3guns.gsc': GSC % g,
                        'blackwing_bo3guns/scripts/compiled/zm_blackwing_bo3guns.gscc': 'old', 'bw_class_guns/mod.json': '{"name":"p"}',
                        'bw_class_guns/lua/bw_class_guns_post.lua': LUA % page, 'stock_mod_zones/mod.json': '{"name":"s"}',
                        **pack('bw_own_theater_guns', {'aa': 100, 'aa2': 50}, A.GUN_MAPS, fx=True), **pack('bw_own_theater_guns2', {'cc': 300}, A.GUN_MAPS)})
        put(self.built, {**pack('bw_guns_rifles', {'bb': 1000, 'dd': 1000}), **pack('bw_own_guns_1', {'my_gun': 20})})
        own = {'facts': {'name': 'My "Gun"', 'kind': 'k', 'tab': 'ar', 'rpm': 600, 'clip': 30, 'reserve': 240, 'reload_ms': 2100, 'pellets': 1, 'spread': 3, 'damage': 70,
                         'pap_name': 'Mine 2', 'pap_clip': 40, 'pap_reserve': 300, 'pap_damage_x10': 15, 'can_pap': True}, 'model': {'muzzle': [12.4, 0, 0], 'sight': 6, 'back': -4}}
        put(self.built + '/_own_guns/guns', {'my_gun/gun.json': json.dumps(own), 'my_gun/icon.png': 'PNG', 'raw_gun/gun.json': json.dumps(own)})
        self.json = self.root + '/cod25/kronos/mods.json'
        with open(self.json, 'wb') as f:
            f.write(b'{\r\n    "enabled": {\r\n        "bw_own_theater_guns": true,\r\n        "bw_own_theater_guns2": false\r\n    }\r\n}\r\n')
        z = types.ModuleType('bw_zone_gate')
        z.check = lambda ff, folder: {'ok': K.read_bytes(ff).decode().split('|')[0] == 'kmod_' + folder, 'zone': 'kmod_' + folder, 'internal': '', 'failed': []}
        m = mock.patch.dict(sys.modules, {'bw_zone_gate': z})
        m.start()
        self.addCleanup(m.stop)
        self.a = A.Armory(K.Game(self.root, self.t + '/keep', lambda: self.busy), self.built)
        self.a.refresh()
        self.before = self.tree()

    def tree(self):
        d = {n: K.read_bytes(self.mods + '/' + n) for n in K.files_of(self.mods) if not n.endswith('.gscc')}
        return dict(d, json=K.read_bytes(self.json))

    def do(self, what, *a):
        return getattr(self.a, what)(*a, lambda *_: None)

    def states(self):
        return {k: g['state'] for k, g in self.a.guns.items()}

    def test_the_real_state(self):
        self.assertEqual(self.states(), {'aa': 'in', 'aa2': 'in', 'bb': 'ready', 'cc': 'packoff', 'dd': 'ready', 'my_gun': 'ready', 'raw_gun': 'converted'})
        self.assertEqual(self.a.guns['aa']['on'][0]['guns'], {'aa': 110, 'aa2': 60}, 'aa2 is its own gun, not a part of aa')

    def test_remove_and_undo_are_exact(self):
        self.do('remove', 'aa')
        self.assertEqual(self.states()['aa'], 'out')
        t = self.a.text(A.SCRIPT)
        self.assertIn('    //BWOFF bw_rg_add("aa", ', t)
        self.assertNotIn('BWOFF bw_rg_add("aa2"', t)
        self.assertIn('--BWOFF { "aa", ', self.a.text(A.PAGE))
        self.assertIn('hand-made fix two', t)
        self.assertFalse(os.path.exists(self.mods + '/blackwing_bo3guns/scripts/compiled/zm_blackwing_bo3guns.gscc'), 'the old compiled script would hide the change')
        self.assertTrue(self.a.game.on('bw_own_theater_guns'), "Kino's pack is never switched off")
        self.do('undo')
        self.assertEqual(self.tree(), self.before)
        self.do('remove', 'aa')
        self.do('install', 'aa')
        self.assertEqual(self.tree(), self.before)

    def test_switch_a_pack_on(self):
        self.do('install', 'cc')
        self.assertEqual(self.states()['cc'], 'in')
        self.do('undo')
        self.assertEqual(self.tree(), self.before)

    def test_add_a_finished_pack(self):
        p = self.a.plan('bb')
        self.assertEqual(p['steps'], [('add', 'bw_guns_rifles', A.GUN_MAPS)])
        self.assertIn('Gun dd', ' '.join(p['say']))
        self.do('install', 'bb')
        self.assertEqual((self.states()['bb'], self.states()['dd']), ('in', 'in'))
        self.assertEqual(json.loads(K.read_bytes(self.mods + '/bw_guns_rifles/mod.json'))['zone_maps'], A.GUN_MAPS)
        self.assertNotIn('zone_maps', json.loads(K.read_bytes(self.built + '/bw_guns_rifles/mod.json')), 'the finished pack itself stays')
        self.do('remove', 'bb')
        self.assertTrue(self.a.game.on('bw_guns_rifles'))
        self.do('remove', 'dd')
        self.assertFalse(self.a.game.on('bw_guns_rifles'), 'its last gun is out: the pack goes off')
        for _ in range(3):
            self.do('undo')
        self.assertEqual(self.tree(), self.before)
        with self.assertRaises(A.Stop):
            self.do('undo')

    def test_only_the_maps_with_room(self):
        put(self.mods, pack('heavy', {'zz': 8_099_000}, [A.GUN_MAPS[0]]))
        self.a.refresh()
        p = self.a.plan('bb')
        self.assertEqual(p['steps'][0][2], A.GUN_MAPS[1:])
        self.assertTrue(any('No room on Ashes' in x for x in p['say']), p['say'])
        self.do('install', 'cc')
        self.assertEqual(json.loads(K.read_bytes(self.mods + '/bw_own_theater_guns2/mod.json'))['zone_maps'], A.GUN_MAPS)
        self.do('undo')
        put(self.mods, pack('heavy', {'zz': 8_099_800}, [A.GUN_MAPS[0]]))
        self.a.refresh()
        self.do('install', 'cc')
        self.assertEqual(json.loads(K.read_bytes(self.mods + '/bw_own_theater_guns2/mod.json'))['zone_maps'], A.GUN_MAPS[1:])
        self.do('undo')
        self.assertEqual(json.loads(K.read_bytes(self.mods + '/bw_own_theater_guns2/mod.json'))['zone_maps'], A.GUN_MAPS)

    def test_no_room_at_all(self):
        put(self.mods, pack('heavy', {'zz': 8_099_900}, A.GUN_MAPS))
        self.a.refresh()
        before = self.tree()
        with self.assertRaises(A.Stop) as e:
            self.do('install', 'bb')
        self.assertIn('No room', str(e.exception))
        self.assertEqual(self.tree(), before)

    def test_running_game(self):
        self.busy = 'BO7'
        for f in (('install', 'bb'), ('remove', 'aa'), ('undo',)):
            with self.assertRaises(A.Stop):
                self.do(*f)
        self.assertEqual(self.tree(), self.before)

    def test_own_gun_gets_its_row(self):
        self.do('install', 'my_gun')
        self.assertEqual(self.states()['my_gun'], 'in')
        t = self.a.text(A.SCRIPT)
        self.assertIn('    bw_rg_upg("dd", "Up", "1 2 3 p");\n    bw_rg_add("my_gun", "My Gun", "k", "600 30 240 21 1 3 70 12 60 4 20", "-", "p");\n    bw_rg_upg("my_gun", "Mine 2", "40 300 15 p");\n}', t)
        self.assertEqual(A.page_rows(self.a.text(A.PAGE))['my_gun']['tab'], 'ar')
        self.assertTrue(os.path.isfile(self.mods + '/bw_class_guns/images/bw_gi_my_gun.png'))
        self.do('undo')
        self.assertEqual(self.tree(), self.before)
        self.assertFalse(os.path.exists(self.mods + '/bw_own_guns_1'))
        self.do('install', 'my_gun')
        self.assertEqual(self.a.text(A.SCRIPT).count('bw_rg_add("my_gun"'), 1, 'never two rows')
        with self.assertRaises(A.Stop) as e:
            self.do('install', 'raw_gun')
        self.assertIn('not built', str(e.exception))

    def test_a_failure_puts_everything_back(self):
        with mock.patch.object(A.Armory, '_rows', side_effect=OSError('no')), self.assertRaises(A.Stop):
            self.do('remove', 'aa')
        real = A.Armory._write

        def bad(s, which, text, box):
            if which is A.PAGE and 'BWOFF' in text:
                raise OSError('disk')
            return real(s, which, text, box)
        with mock.patch.object(A.Armory, '_write', bad), self.assertRaises(A.Stop) as e:
            self.do('remove', 'aa')
        self.assertIn('back as it was', str(e.exception))
        self.assertEqual(self.tree(), self.before)

    def test_update_only_when_newer(self):
        self.do('install', 'bb')
        with self.assertRaises(A.Stop):
            self.do('install', 'bb')
        put(self.built, pack('bw_guns_rifles', {'bb': 1000, 'dd': 1000}, body='new'))
        later = os.path.getmtime(self.mods + '/bw_guns_rifles/mod.ff') + 60
        os.utime(self.built + '/bw_guns_rifles/mod.ff', (later, later))
        self.a.refresh()
        self.assertTrue(self.a.newer('bb'))
        self.do('install', 'bb')
        self.assertIn(b'new', K.read_bytes(self.mods + '/bw_guns_rifles/mod.ff'))
        self.assertIsNone(self.a.newer('bb'))
        self.do('undo')
        self.assertNotIn(b'new', K.read_bytes(self.mods + '/bw_guns_rifles/mod.ff'))

    def test_pack_got_a_gun_later(self):
        self.do('install', 'my_gun')
        put(self.built, pack('bw_own_guns_1', {'my_gun': 20, 'raw_gun': 30}, body='two'))
        later = os.path.getmtime(self.mods + '/bw_own_guns_1/mod.ff') + 60
        os.utime(self.built + '/bw_own_guns_1/mod.ff', (later, later))
        self.a.refresh()
        self.assertEqual(self.states()['raw_gun'], 'ready')
        self.assertEqual([x[0] for x in self.a.plan('raw_gun')['steps']], ['update', 'new row'])
        self.do('install', 'raw_gun')
        self.assertEqual((self.states()['raw_gun'], self.states()['my_gun']), ('in', 'in'))
        self.do('undo')
        self.do('undo')
        self.assertFalse(os.path.exists(self.mods + '/bw_own_guns_1'))

    def test_the_page_stays_good_lua(self):
        self.do('remove', 'aa')
        self.assertEqual(A.lua_ok(self.a.text(A.PAGE)), '')

    def test_problem_is_said(self):
        self.a.game.switch({'stock_mod_zones': False})
        self.a.refresh()
        self.assertIn('stock_mod_zones', self.a.problem)
        self.assertTrue(self.a.plan('bb')['no'])


    # ------------------------------------------------------------------------ 12-23: what the check of the tool found
    def mod(self, folder, what='mod.json'):
        return json.loads(K.read_bytes('%s/%s/%s' % (self.mods, folder, what)))

    def no_fx(self):
        """the real case of 12-23: the pack with the guns has no effects, the second one has them and is off"""
        put(self.mods, {**pack('bw_own_theater_guns', {'aa': 100, 'aa2': 50}, A.GUN_MAPS), **pack('bw_own_theater_guns2', {'cc': 300}, A.GUN_MAPS, fx=True)})
        put(self.built, {'bw_guns_fx/mod.json': '{"name":"fx"}', 'bw_guns_fx/mod.ff': 'kmod_bw_guns_fx|', 'bw_guns_fx/bw_models.json': json.dumps({'models': [{'name': 'bw_fx_air_1', 'verts': 9}]})})
        self.a.refresh()

    def test_effects_missing_is_seen_and_repaired(self):
        self.no_fx()
        before = self.tree()
        self.assertEqual(self.a.no_effects('aa'), A.GUN_MAPS)
        p = self.a.plan('aa')
        self.assertEqual(p['steps'], [('on', 'bw_own_theater_guns2', None)], 'the pack in the game comes before the small one, or its names would be there twice')
        self.assertIn('Gun cc', ' '.join(p['say']))
        self.do('install', 'aa')
        self.assertEqual((self.a.no_effects('aa'), self.states()['cc']), ([], 'in'))
        self.assertIn('already', self.a.plan('aa')['no'])
        self.do('undo')
        self.assertEqual(self.tree(), before)
        self.assertNotIn(('built', 'bw_guns_fx'), self.a.packs, 'no gun pack')

    def test_effects_from_the_small_pack_only_without_another(self):
        self.no_fx()
        put(self.mods, pack('bw_own_theater_guns2', {'cc': 300}, A.GUN_MAPS))
        self.a.refresh()
        before = self.tree()
        self.assertEqual(self.a.plan('aa')['steps'], [('add', 'bw_guns_fx', A.GUN_MAPS)])
        self.assertEqual([s[1] for s in self.a.plan('bb')['steps']], ['bw_guns_rifles', 'bw_guns_fx'], 'a new gun brings them too')
        self.do('install', 'bb')
        self.assertEqual(self.a.no_effects('bb') + self.a.no_effects('aa'), [])
        self.do('undo')
        self.assertEqual(self.tree(), before)

    def test_the_last_effects_stay(self):
        put(self.mods, {**pack('bw_own_theater_guns', {'aa': 100, 'aa2': 50}, A.GUN_MAPS), **pack('bw_guns_x', {'bb': 5}, A.GUN_MAPS, fx=True)})
        self.a.refresh()
        self.do('remove', 'bb')
        self.assertTrue(self.a.game.on('bw_guns_x'), 'aa needs its effects')
        self.assertEqual(self.a.idle('bb'), {})
        with self.assertRaises(A.Stop):
            self.do('pack_off', 'bb', 'bw_guns_x')

    def test_no_name_twice(self):
        put(self.built, pack('bw_guns_rifles', {'bb': 1000, 'aa': 5}))
        self.a.refresh()
        p = self.a.plan('bb')
        self.assertEqual((p['steps'], p['why']), ([], 'twice'))
        self.assertIn('Gun aa', p['no'])
        with self.assertRaises(A.Stop):
            self.do('install', 'bb')
        self.assertEqual(self.tree(), self.before)
        self.do('install', 'cc')                                            # the second theater pack holds nothing twice

    def test_small_packs_first(self):
        put(self.built, {**pack('bw_guns_wonder', {'bb': 10, 'aa': 5}), **pack('bw_own_theater_guns3', {'bb': 900}, ['zm_sat_firefly'])})
        self.a.refresh()
        p = self.a.plan('bb')
        self.assertEqual(p['steps'], [('add', 'bw_own_theater_guns3', ['zm_sat_firefly'])], 'has light, holds nothing twice, and keeps the map it was made for')
        self.assertIn('Works on Ashes of the Damned only', ' '.join(p['say']))
        self.do('install', 'bb')
        self.assertEqual((self.a.where('bb'), self.a.notes('bb')), (['zm_sat_firefly'], ['only on Ashes', 'hands OK', 'no sound yet', 'fx OK']))
        self.assertEqual(self.a.notes('aa'), ['4 of 6 maps', 'hands OK', 'no sound yet', 'fx OK'])
        self.assertIn('already', self.a.plan('bb')['no'], 'a pack made for one map is not put on more by itself')
        self.do('undo')
        self.assertEqual(self.tree(), self.before)
        put(self.mods, pack('bw_own_theater_guns4', {'dd': 900}, ['zm_sat_firefly']))      # or it is in the game already
        self.a.refresh()
        self.assertEqual((self.states()['dd'], self.a.notes('dd')), ('in', ['only on Ashes', 'hands OK', 'no sound yet', 'fx OK']))

    def test_dark_packs_are_named(self):
        self.assertIn('darker', ' '.join(self.a.plan('bb')['say']))
        put(self.built, pack('bw_guns_rifles', {'bb': 1000}, light=.3))
        self.a.refresh()
        self.assertNotIn('darker', ' '.join(self.a.plan('bb')['say']))
        self.assertNotIn('darker', ' '.join(self.a.plan('cc')['say']))

    def test_the_maps_come_from_the_own_map_plan(self):
        four = ['zm_sat_ruby', 'zm_sat_mantis', 'zm_sat_firefly', 'zm_sat_locust']
        put(self.mods, pack('bw_own_theater_guns', {'aa': 100, 'aa2': 50}, four, fx=True))
        self.a.refresh()
        self.assertEqual(self.a.plan('bb')['steps'][0][2], four)
        self.assertIn('zm_sat_locust', self.a.room())
        self.assertLessEqual(len(self.a.home()), 4, 'the loader takes no more')

    def test_a_pack_for_every_map_counts_on_every_map(self):
        put(self.mods, pack('bw_all', {'zz': 777}))
        self.a.refresh()
        self.assertEqual((self.a.used('zm_sat_hornet'), self.a.used('zm_sat_ruby')), ((787, 1), (787 + 171, 2)))

    def test_later_on_the_rest_of_the_maps(self):
        put(self.mods, pack('heavy', {'zz': 8_099_000}, [A.GUN_MAPS[0]]))
        self.a.refresh()
        self.do('install', 'bb')
        self.assertEqual(self.a.notes('bb'), ['not on Ashes', 'hands OK', 'no sound yet', 'fx OK'])
        self.assertIn('No room on Ashes', self.a.plan('bb')['no'])
        self.a.game.switch({'heavy': False})
        self.a.refresh()
        now = self.tree()
        self.assertEqual(self.a.plan('bb')['steps'], [('maps', 'bw_guns_rifles', A.GUN_MAPS)])
        self.do('install', 'bb')
        self.assertEqual((self.mod('bw_guns_rifles')['zone_maps'], self.a.where('bb')), (A.GUN_MAPS, A.GUN_MAPS))
        self.assertIn('already', self.a.plan('bb')['no'])
        self.do('undo')
        self.assertEqual(self.mod('bw_guns_rifles')['zone_maps'], json.loads(now['bw_guns_rifles/mod.json'])['zone_maps'])
        self.do('remove', 'bb')
        self.do('remove', 'dd')
        self.assertFalse(self.a.game.on('bw_guns_rifles'))
        self.do('install', 'bb')
        self.assertEqual(self.mod('bw_guns_rifles')['zone_maps'], A.GUN_MAPS, 'back on all its maps, not on the short list')
        j = self.mod('bw_guns_rifles')
        put(self.mods, {'bw_guns_rifles/mod.json': json.dumps(dict(j, zone_maps=['zm_sat_ruby']))})
        self.a.refresh()
        self.assertIn('already', self.a.plan('bb')['no'], 'a list that somebody else chose stays')
    def test_a_lightsaber_says_what_it_really_has(self):
        """its own mod (script, recordings, effects, crystal) counts, not the gun script; without that mod the words are the old ones"""
        import bw_sabers as SB
        k, e = SB.PREFIX + 'frost', SB.data('elements')
        p = self.mods + '/blackwing_bo3guns/scripts/zm_blackwing_bo3guns.gsc'
        s = open(p, encoding='utf-8').read().replace('    bw_rg_names();', '    bw_rg_names();\n    bw_rg_add("%s", "Lightsaber", "m", "100 1 1 1 1 1 1 1 1 1 1", "f", "p");' % k)
        put(self.mods, {'blackwing_bo3guns/scripts/zm_blackwing_bo3guns.gsc': s, **pack('bw_lightsabers', {k: 10, k + '_t': 10}, ['zm_sat_firefly'])})
        j = json.load(open(self.root + '/cod25/kronos/mods.json', encoding='utf-8'))
        j['enabled'].update({'bw_lightsabers': True, SB.MOD: True})
        put(self.root + '/cod25/kronos', {'mods.json': json.dumps(j)})
        r = self.a
        r.refresh()
        self.assertNotIn('crystal: Cryo', r.has(k))
        put(self.mods, {SB.MOD + '/' + SB.SCRIPT: 'bwl_add(1, "frost", "x");\nbwl_path(1, "1");\nlevel.bwl_sn["a"] = "one";\n' + ''.join('bwl_load("x", "%s");\n' % n for n in [*e['light_fx'].values(), *e['base'].values()])})
        put(self.root + '/cod25/kronos/Assets/Audio/bw_saber', {'one.ogg': 'x'})
        r.refresh()
        self.assertEqual(r.has(k), ['hands OK', 'sound OK', 'fx OK', 'moves OK', 'crystal: Cryo'])

    def test_silent_guns_get_a_sound(self):
        p = self.a.path(A.SCRIPT)
        t = K.read_bytes(p).decode()
        t = t.replace('bw_rg_names();\n', 'bw_rg_names();\n    level.bw_rg_aka["kn44_f"] = #"one";\n    level.bw_rg_aka["kn44_r"] = #"hash_1";\n    level.bw_rg_aka["icr1_r"] = #"two";\n    level.bw_rg_aka["bb_f"] = #"mine";\n', 1)
        for k in ('aa', 'bb', 'dd'):
            t = t.replace('bw_rg_add("%s", "Gun %s", "k", "600 30 240 25 1 3 70 12 60 4 20", "f"' % (k, k), 'bw_rg_add("%s", "Gun %s", "k", "600 30 240 25 1 3 70 12 60 4 20", "-"' % (k, k))
        put(self.mods, {'blackwing_bo3guns/scripts/zm_blackwing_bo3guns.gsc': t})
        self.a.refresh()
        was = self.tree()
        self.assertEqual(sorted(self.a.silent()), ['bb', 'dd'], 'aa is an smg and no smg has a sound here')
        self.do('give_sounds')
        n = self.a.text(A.SCRIPT)
        s = A.script_rows(n)
        self.assertEqual((s['aa']['snd'], s['bb']['snd'], s['dd']['snd']), ('-', 'f', 'fr'))
        self.assertIn('bw_rg_upg("dd", "Up", "1 2 3 p");\n    level.bw_rg_aka["dd_f"] = level.bw_rg_aka["kn44_f"];\n    level.bw_rg_aka["dd_r"] = level.bw_rg_aka["icr1_r"];\n', n)
        self.assertNotIn('"bb_f"] = level', n, 'its own recording stays')
        self.assertTrue(self.a.guns['dd']['sound'])
        self.assertEqual(self.a.silent(), {})
        with self.assertRaises(A.Stop):
            self.do('give_sounds')
        self.do('install', 'my_gun')                                        # a new gun of your own brings its sound with it, behind the last lines
        n = self.a.text(A.SCRIPT)
        self.assertEqual(A.script_rows(n)['my_gun']['snd'], 'fr')
        self.assertLess(n.index('"dd_r"] ='), n.index('bw_rg_add("my_gun"'))
        b = A.row_block(n, 'my_gun')
        self.assertIn('level.bw_rg_aka["my_gun_r"] = level.bw_rg_aka["icr1_r"];', n[b[0]:b[1]])
        self.do('undo')
        self.do('undo')
        self.assertEqual(self.tree(), was)

    def test_tidy_the_class_page(self):
        self.assertEqual(self.a.untidy(), {'bb': False, 'cc': False, 'dd': False})
        self.do('tidy')
        t = self.a.text(A.PAGE)
        self.assertEqual([k for k, g in A.page_rows(t).items() if g['on']], ['aa', 'aa2'])
        self.assertEqual(self.a.text(A.SCRIPT).encode(), self.before['blackwing_bo3guns/scripts/zm_blackwing_bo3guns.gsc'], 'the script looks itself')
        with self.assertRaises(A.Stop):
            self.do('tidy')
        tidy = self.tree()
        self.do('install', 'bb')
        self.assertEqual([k for k, g in A.page_rows(self.a.text(A.PAGE)).items() if g['on']], ['aa', 'aa2', 'bb', 'dd'], 'also the other gun of the pack')
        self.assertEqual(self.a.untidy(), {})
        self.do('undo')
        self.assertEqual(self.tree(), tidy)
        self.do('remove', 'aa')
        self.do('undo')
        self.assertEqual(self.tree(), tidy)
        self.do('undo')
        self.assertEqual(self.tree(), self.before)

    def test_theater_pack_can_be_updated(self):
        self.assertFalse(self.a.compared('aa'))
        put(self.built, pack('bw_own_theater_guns', {'aa': 100, 'aa2': 50}, ['zm_sat_firefly'], body='new', fx=True))
        later = os.path.getmtime(self.mods + '/bw_own_theater_guns/mod.ff') + 60
        os.utime(self.built + '/bw_own_theater_guns/mod.ff', (later, later))
        self.a.refresh()
        self.assertTrue(self.a.compared('aa'))
        with mock.patch.object(K, 'sha', wraps=K.sha) as h:
            os.utime(self.built + '/bw_own_theater_guns/mod.ff', (later, later))
            for k in ('aa', 'aa2', 'aa'):
                self.assertTrue(self.a.newer(k))
            self.assertLessEqual(h.call_count, 2, 'one look per pack, not per gun')
        self.assertIn('All 2 guns', ' '.join(self.a.plan('aa')['say']))
        self.do('install', 'aa')
        self.assertEqual(self.mod('bw_own_theater_guns')['zone_maps'], A.GUN_MAPS, 'the maps of the installed one stay')
        self.assertIsNone(self.a.newer('aa2'))
        self.do('undo')
        self.assertEqual(self.tree(), self.before)

    def test_an_update_never_takes_the_last_effects(self):
        put(self.built, pack('bw_own_theater_guns', {'aa': 100}, ['zm_sat_firefly'], body='new'))
        put(self.mods, pack('bw_x_guns', {'zz': 5}, A.GUN_MAPS))
        with open(self.mods + '/blackwing_bo3guns/scripts/zm_blackwing_bo3guns.gsc', 'rb') as f:
            t = f.read().decode()
        put(self.mods, {'blackwing_bo3guns/scripts/zm_blackwing_bo3guns.gsc': t.replace('    bw_rg_add("bb"', '    bw_rg_add("zz", "Gun zz", "k", "600 30 240 25 1 3 70 12 60 4 20", "f", "p");\n    bw_rg_add("bb"')})
        later = os.path.getmtime(self.mods + '/bw_own_theater_guns/mod.ff') + 60
        os.utime(self.built + '/bw_own_theater_guns/mod.ff', (later, later))
        self.a.refresh()
        self.assertIn('effects', self.a.plan('aa')['no'])

    def test_a_whole_theater_pack_off_only_when_asked(self):
        self.do('install', 'cc')
        self.do('remove', 'cc')
        self.assertTrue(self.a.game.on('bw_own_theater_guns2'))
        self.assertEqual(self.a.idle('cc'), {'bw_own_theater_guns2': 310})
        self.do('pack_off', 'cc', 'bw_own_theater_guns2')
        self.assertFalse(self.a.game.on('bw_own_theater_guns2'))
        for _ in range(3):
            self.do('undo')
        self.assertEqual(self.tree(), self.before)
        with self.assertRaises(A.Stop):
            self.do('pack_off', 'aa', 'bw_own_theater_guns')

    def test_undo_looks_first(self):
        self.do('install', 'my_gun')
        src = self.t + '/friend'
        put(src, pack('bw_own_guns_1', {'my_gun': 21}, body='friend'))
        r = K.look(src, self.a.game)
        K.add(r['mods'], self.a.game, 'friend.zip', lambda *_: None)
        self.a.refresh()
        now = self.tree()
        for _ in range(2):
            with self.assertRaises(A.Stop) as e:
                self.do('undo')
            self.assertIn('Kronos Merge', str(e.exception))
            self.assertIn('friend.zip', str(e.exception))
            self.assertEqual(self.tree(), now, 'nothing half done')
        K.undo(self.a.game, None, lambda *_: None)
        self.do('undo')
        self.assertEqual(self.tree(), self.before)

    def test_a_broken_undo_puts_everything_back(self):
        self.do('install', 'my_gun')
        now = self.tree()
        with mock.patch.object(K, 'undo', side_effect=OSError('disk')), self.assertRaises(A.Stop) as e:
            self.do('undo')
        self.assertIn('as it was before', str(e.exception))
        self.assertEqual(self.tree(), now)
        self.do('undo')
        self.assertEqual(self.tree(), self.before)

    def view(self, k='my_gun', v='- - - 24 4 5 y 0 0'):
        p = '%s/_own_guns/guns/%s/gun.json' % (self.built, k)
        with open(p, encoding='utf-8') as f:
            j = json.load(f)
        j['facts'].pop('view', None)
        if v:
            j['facts']['view'] = v
        put(self.built, {'_own_guns/guns/%s/gun.json' % k: json.dumps(j)})
        self.a.refresh()

    def test_own_gun_with_hands(self):
        self.view()
        self.do('install', 'my_gun')
        t = self.a.text(A.SCRIPT)
        self.assertIn('"-", "p");\n    bw_rg_view("my_gun", "- - - 24 4 5 y 0 0");\n    bw_rg_upg("my_gun"', t, 'right behind its own bw_rg_add')
        self.view(v=None)                                                   # the gun changes later: undo still takes out exactly what was written
        self.do('undo')
        self.assertEqual(self.tree(), self.before)
        self.view(v='a f r 1 2 y"); evil(')
        with self.assertRaises(A.Stop):
            A.own_rows('my_gun', self.a.own)

    def test_own_gun_built_again_with_hands(self):
        put(self.built, pack('bw_own_guns_1', {'my_gun': 20}, hands=False))
        self.a.refresh()
        self.assertEqual(self.a.notes('my_gun'), ['no hands yet', 'no sound yet'])
        self.assertIn('My "Gun" has no hands yet and no sound yet.', self.a.plan('my_gun')['say'])
        self.do('install', 'my_gun')
        self.assertIn('no hands yet', self.a.notes('my_gun'))
        now = self.tree()
        put(self.built, pack('bw_own_guns_1', {'my_gun': 20}, body='two', light=.3))
        later = os.path.getmtime(self.mods + '/bw_own_guns_1/mod.ff') + 60
        os.utime(self.built + '/bw_own_guns_1/mod.ff', (later, later))
        self.view()
        self.assertEqual([s[0] for s in self.a.plan('my_gun')['steps']], ['update', 'lines'])
        self.do('install', 'my_gun')
        self.assertIn('"-", "p");\n    bw_rg_view("my_gun", "- - - 24 4 5 y 0 0");\n    bw_rg_upg("my_gun"', self.a.text(A.SCRIPT))
        self.assertNotIn('no hands yet', self.a.notes('my_gun'))
        self.do('undo')
        self.assertEqual(self.tree(), now)

    # ------------------------------------------------------------------------ 12-23, second look
    def newer(self, folder, files):
        """a newer finished pack in the built folder"""
        put(self.built, files)
        later = os.path.getmtime(self.mods + '/%s/mod.ff' % folder) + 60
        os.utime(self.built + '/%s/mod.ff' % folder, (later, later))

    def test_two_steps_share_the_room(self):
        M = A.GUN_MAPS
        put(self.mods, {**pack('heavy', {'zz': 5_000_000}, [M[0]]), **pack('heavy2', {'zq': 1_000_000}, [M[0]]), **pack('bw_own_theater_guns', {'aa': 100, 'aa2': 50}, M),
                        **pack('bw_own_theater_guns2', {'cc': 2_000_000}, M, fx=True)})
        put(self.built, pack('bw_guns_rifles', {'bb': 2_500_000, 'dd': 10}))
        self.a.refresh()
        self.do('install', 'bb')
        self.assertEqual(self.mod('bw_guns_rifles')['zone_maps'], M[1:])
        self.a.game.switch({'heavy2': False, 'bw_own_theater_guns2': False})
        self.a.refresh()
        look = lambda: {n: json.loads(b) if n.endswith('.json') else b for n, b in self.tree().items()}     # the map list goes back, the file's spaces may differ
        now = look()
        p = self.a.plan('bb')
        self.assertEqual(p['steps'], [('maps', 'bw_guns_rifles', M), ('on', 'bw_own_theater_guns2', M[1:])], 'each fits on Ashes alone, not both')
        self.assertIn('No room on Ashes', self.a.fits(self.a.packs[('in', 'bw_own_theater_guns2')], M, [(self.a.packs[('in', 'bw_guns_rifles')], [M[0]])])[1])
        self.assertEqual(self.a.too_much(p['steps']), '')
        self.do('install', 'bb')
        self.assertTrue(all(pts <= K.POINTS for pts, _n in self.a.room().values()), self.a.room())
        self.do('undo')
        self.assertEqual(look(), now)
        with mock.patch.object(A.Armory, 'fits', lambda s, q, maps, more=(): (list(maps), '')), self.assertRaises(A.Stop) as e:
            self.do('install', 'bb')                                        # the last look before the first write
        self.assertIn('too much for Ashes of the Damned: 9,500,', str(e.exception))
        self.assertEqual(look(), now)
        self.assertEqual(len([r for r in self.a.history() if r['state'] == 'in']), 1)

    def test_two_packs_of_one_gun_share_the_room(self):
        M = A.GUN_MAPS
        put(self.mods, {**pack('bw_x_guns', {'bb': 3_000_000}, [M[1]], hands=False), **pack('bw_y_guns', {'cc': 5_200_000}, [M[1]])})
        self.a.refresh()
        x, y = [self.a.packs[('in', f)] for f in ('bw_x_guns', 'bw_y_guns')]
        self.assertEqual(self.a.fits(y, [M[0]])[0], [M[0]])
        with mock.patch.object(A.Armory, 'maps_for', lambda s, q: [M[0], M[1]]):
            p = {'steps': [], 'say': []}
            self.assertEqual([(q['folder'], m) for q, m in self.a.wider(p, {'on': [x, y]})], [('bw_x_guns', [M[0]])])
        self.assertIn('No room on Ashes', ' '.join(p['say']))

    def test_a_newer_pack_that_cannot_go_in(self):
        M = A.GUN_MAPS
        self.no_fx()
        self.newer('bw_own_theater_guns', pack('bw_own_theater_guns', {'aa': 8_099_999, 'aa2': 50}, body='new'))
        self.a.refresh()
        now, p = self.tree(), self.a.plan('aa')
        self.assertIn('too big', p['blocked'])
        self.assertIsNone(p['no'])
        self.assertEqual(p['steps'], [('on', 'bw_own_theater_guns2', None)], 'the effects can still go on')
        self.do('install', 'aa')
        self.assertEqual(self.a.no_effects('aa'), [])
        self.assertIn('too big', self.a.plan('aa')['no'], 'nothing left to do, and why the newer one stays out')
        self.do('undo')
        self.assertEqual(self.tree(), now)
        self.newer('bw_own_theater_guns', pack('bw_own_theater_guns', {'aa': 200, 'aa2': 50}, M, body='new'))
        self.a.refresh()
        self.assertEqual(self.a.plan('aa')['steps'], [('update', 'bw_own_theater_guns'), ('on', 'bw_own_theater_guns2', None)], 'one click for both')
        self.do('install', 'aa')
        self.assertEqual((self.a.no_effects('aa'), self.a.newer('aa')), ([], None))
        self.do('undo')
        self.assertEqual(self.tree(), now)

    def test_an_update_counts_only_the_difference(self):
        M = A.GUN_MAPS
        put(self.mods, {**pack('bw_own_theater_guns', {'aa': 5_000_000}, M), **pack('bw_own_theater_guns2', {'cc': 2_000_000}, M, fx=True)})
        self.newer('bw_own_theater_guns', pack('bw_own_theater_guns', {'aa': 5_100_000}, M, body='new'))
        self.a.refresh()
        self.assertEqual(self.a.plan('aa')['steps'], [('update', 'bw_own_theater_guns'), ('on', 'bw_own_theater_guns2', None)])
        self.assertEqual(self.a.too_much(self.a.plan('aa')['steps']), '')

    def test_undo_that_stops_after_the_pack_is_out(self):
        self.do('install', 'my_gun')
        with mock.patch.object(K.Game, 'switch', side_effect=A.Stop('Close BO7 first. Nothing was changed.')), self.assertRaises(A.Stop) as e:
            self.do('undo')
        t = str(e.exception)
        self.assertFalse(os.path.exists(self.mods + '/bw_own_guns_1'))
        self.assertIn('Undo stopped halfway (Close BO7 first)', t)
        self.assertIn('Press Undo again', t)
        self.assertNotIn('as it was before', t)
        self.assertNotIn('Nothing was changed', t)
        self.a.refresh()
        self.assertEqual(self.states()['my_gun'], 'ready')
        self.do('undo')
        self.assertEqual(self.tree(), self.before)

    def test_undo_of_an_update_that_stops_in_the_pack(self):
        self.do('install', 'bb')
        first = self.tree()
        self.newer('bw_guns_rifles', pack('bw_guns_rifles', {'bb': 1000, 'dd': 1000}, body='new'))
        self.a.refresh()
        self.do('install', 'bb')
        now, n, real = self.tree(), [0], K._copy

        def bad(a, b, at):
            n[0] += 1
            if n[0] == at:
                raise OSError('disk full')
            return real(a, b)
        with mock.patch.object(K, '_copy', lambda a, b: bad(a, b, 1)), self.assertRaises(A.Stop) as e:
            self.do('undo')
        self.assertIn('as it was before', str(e.exception))
        self.assertEqual(self.tree(), now, 'nothing of the pack was touched, so that is true')
        n[0] = 0
        with mock.patch.object(K, '_copy', lambda a, b: bad(a, b, 5)), self.assertRaises(A.Stop) as e:
            self.do('undo')
        self.assertIn('halfway', str(e.exception))
        self.do('undo')
        self.assertEqual(self.tree(), first)

    def gun(self, view, muzzle, name='My "Gun"'):
        """my_gun converted again: other places for muzzle and sight"""
        p = self.built + '/_own_guns/guns/my_gun/gun.json'
        with open(p, encoding='utf-8') as f:
            j = json.load(f)
        j['facts'].update(name=name, clip=31)
        j['facts'].pop('view', None)
        if view:
            j['facts']['view'] = view
        j['model']['muzzle'][0] = muzzle
        put(self.built, {'_own_guns/guns/my_gun/gun.json': json.dumps(j), '_own_guns/guns/my_gun/gun.cast': 'x'})
        os.utime(self.built + '/_own_guns/guns/my_gun/gun.cast', (1, 1))

    def test_an_update_brings_the_new_numbers(self):
        self.view()
        self.do('install', 'my_gun')
        now = self.tree()
        self.gun('- - - 31 9 2 y 55 12', 33)
        self.a.refresh()
        self.assertIn('already', self.a.plan('my_gun')['no'], 'converted again but not built: the lines stay')
        self.newer('bw_own_guns_1', pack('bw_own_guns_1', {'my_gun': 20}, body='two'))
        self.a.refresh()
        p = self.a.plan('my_gun')
        self.assertEqual([s[0] for s in p['steps']], ['update', 'lines'])
        self.assertIn('The numbers of My Gun on the gun list change with it.', p['say'])
        self.do('install', 'my_gun')
        t = self.a.text(A.SCRIPT)
        self.assertIn('    bw_rg_upg("dd", "Up", "1 2 3 p");\n    bw_rg_add("my_gun", "My Gun", "k", "600 31 240 21 1 3 70 33 60 4 20", "-", "p");\n    bw_rg_view("my_gun", "- - - 31 9 2 y 55 12");\n'
                      '    bw_rg_upg("my_gun", "Mine 2", "40 300 15 p");\n}', t)
        self.assertEqual(t.count('"my_gun"'), 4, 'three lines and its number')
        self.assertIn('Magazine 31', A.page_rows(self.a.text(A.PAGE))['my_gun']['about'])
        self.assertIn('already', self.a.plan('my_gun')['no'])
        self.do('undo')
        self.assertEqual(self.tree(), now)
        self.do('undo')
        self.assertEqual(self.tree(), self.before)

    def test_new_numbers_keep_a_gun_off_that_is_off(self):
        put(self.built, pack('bw_own_guns_1', {'my_gun': 20, 'raw_gun': 30}, hands=False))
        self.a.refresh()
        self.do('install', 'my_gun')
        self.do('install', 'raw_gun')
        self.do('remove', 'my_gun')
        now = self.tree()
        self.gun('- - - 31 9 2 y 55 12', 33)
        self.view('raw_gun')
        self.newer('bw_own_guns_1', pack('bw_own_guns_1', {'my_gun': 20, 'raw_gun': 30}, body='two'))
        self.a.refresh()
        self.assertEqual(sorted(s[:2] for s in self.a.plan('raw_gun')['steps']), [('lines', 'my_gun'), ('lines', 'raw_gun'), ('update', 'bw_own_guns_1')])
        self.do('install', 'raw_gun')
        t = self.a.text(A.SCRIPT)
        self.assertIn('    //BWOFF bw_rg_add("my_gun", "My Gun", "k", "600 31 240 21 1 3 70 33 60 4 20", "-", "p");\n    bw_rg_view("my_gun", "- - - 31 9 2 y 55 12");', t)
        self.assertEqual((self.states()['my_gun'], self.states()['raw_gun']), ('out', 'in'))
        self.assertFalse(A.page_rows(self.a.text(A.PAGE))['my_gun']['on'])
        self.do('undo')
        self.assertEqual(self.tree(), now)

    def test_numbers_only_from_the_files_the_pack_was_made_from(self):
        self.view()
        self.do('install', 'my_gun')
        self.gun('- - - 31 9 2 y 55 12', 33)
        self.newer('bw_own_guns_1', pack('bw_own_guns_1', {'my_gun': 20}, body='two'))
        cast = self.built + '/_own_guns/guns/my_gun/gun.cast'
        later = os.path.getmtime(self.built + '/bw_own_guns_1/mod.ff') + 60
        os.utime(cast, (later, later))                                      # and converted once more after that
        self.a.refresh()
        self.assertEqual([s[0] for s in self.a.plan('my_gun')['steps']], ['update'])
        self.gun(None, 33)
        self.a.refresh()
        self.assertEqual([s[0] for s in self.a.plan('my_gun')['steps']], ['update'], 'the pack has hands, the file does not know them')

    def test_a_friends_pick(self):
        n = A.pick_code('my_gun')
        self.assertTrue(500 <= n <= 999)
        self.do('install', 'my_gun')
        import bw_class_pick_codes as CP
        s, p = self.a.text(A.SCRIPT), self.a.text(A.PAGE)
        self.assertEqual((CP.gsc_codes(s), CP.lua_codes(p)), ({'aa': 1, 'my_gun': n}, {'aa': 1, 'my_gun': n}))
        self.assertEqual(A.lua_ok(p), '')
        self.do('undo')
        self.assertEqual(self.tree(), self.before)
        put(self.mods, {'bw_class_guns/lua/bw_class_guns_post.lua': self.a.text(A.PAGE).replace('    aa = 1,', '    aa = 1,\n    bb = %d,' % n)})
        self.a.refresh()
        self.assertIn('cannot go in', ' '.join(self.a.plan('my_gun')['say']),
                      'bb has the number my_gun\'s name makes: the plan says so')
        now = self.tree()
        with self.assertRaises(A.Stop):
            self.do('install', 'my_gun')
        self.assertEqual(self.tree(), now, 'the install stops before anything is written')
        s, p = self.a.text(A.SCRIPT), self.a.text(A.PAGE)
        self.assertEqual((CP.gsc_codes(s), CP.lua_codes(p)), ({'aa': 1}, {'aa': 1, 'bb': n}),
                         'never another number here: a friend sends only the number, and the host looks it up in its own list, '
                         'so a number only this PC would give would hand the friend the wrong gun')

    def test_a_taken_number_comes_back_without_rows(self):
        """the number is made from the name, the same on every PC: when another gun has it, no rows come back and that gun is named —
        never a different number only this PC would give"""
        n = A.pick_code('my_gun')
        s = '// BW_PICK_CODES begin\nbw_rg_pcodes()\n{\n    level.bw_rg_pc = [];\n    level.bw_rg_pc[%d] = "bb";\n}\n// BW_PICK_CODES end\n' % n
        p = 'do\n  local CODES = {\n    bb = %d,\n  }\nend\n' % n
        self.assertEqual(A.code_rows('my_gun', s, p), (None, 'bb'))

    def test_no_number_free_comes_back_without_rows(self):
        taken = {A.pick_code('my_gun'): 'bb'}
        taken.update({c: 'g%d' % c for c in range(500, 1000) if c not in taken})
        s = '// BW_PICK_CODES begin\nbw_rg_pcodes()\n{\n    level.bw_rg_pc = [];\n%s\n}\n// BW_PICK_CODES end\n' % '\n'.join(
            '    level.bw_rg_pc[%d] = "%s";' % (c, g) for c, g in sorted(taken.items()))
        p = 'do\n  local CODES = {\n%s\n  }\nend\n' % '\n'.join('    %s = %d,' % (g, c) for c, g in sorted(taken.items()))
        self.assertEqual(A.code_rows('my_gun', s, p), (None, 'bb'), 'every number taken is the same answer as one taken: no rows, and the gun that has this one is named')

    def test_the_known_own_guns_have_different_numbers(self):
        ks = 'food_churner food_corncob food_drumstick sw_a280 sw_bowcaster sw_dc17 sw_dl44 sw_e11 sw_z6 t4_ppsh t5_ak47 t5_commando t6_an94 t6_blundergat t6_dsr50 t8_icr7 t8_paladin_hb50 ' \
             't9_amp63 t9_krig6 t9_pi_1911 zm_outbreak_saber_held_frost'.split()
        self.assertEqual(len({A.pick_code(k) for k in ks}), len(ks))
        self.assertEqual(A.pick_code('sw_e11'), 820, 'the same on every PC, for ever')


class Build(unittest.TestCase):
    """build_mine around own_weapon.build_packs, with a stand-in for it"""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix='armory_', dir=os.environ.get('BW_TEST_TMP') or None)
        self.o = types.ModuleType('own_weapon')
        self.o.Place = lambda *a: types.SimpleNamespace(ff=self.t)
        self.r = {'pack': 'bw_own_guns_2', 'built': ['bw_own_guns_2'], 'left_out': {}, 'waiting': [], 'no_hands': []}
        self.o.build_packs = lambda key, pl, log: self.r
        m = mock.patch.dict(sys.modules, {'own_weapon': self.o})
        m.start()
        self.addCleanup(m.stop)

    def fail(self, e):
        def f(*_a):
            raise e
        self.o.build_packs = f

    def test_built_only_when_it_is_there(self):
        with self.assertRaises(A.Stop) as e:
            A.build_mine('dl44', print)
        self.assertIn('not built', str(e.exception))
        put(self.t, pack('bw_own_guns_2', {'other': 5}))
        with self.assertRaises(A.Stop):
            A.build_mine('dl44', print)
        put(self.t, pack('bw_own_guns_2', {'dl44': 5}))
        self.assertEqual(A.build_mine('dl44', print), self.r)

    def job(self, what):
        import io
        with mock.patch('sys.stdout', new_callable=io.StringIO) as out:
            A._job('convert', what, self.t)
        return json.loads(out.getvalue().split('BW_RESULT ')[1])

    def test_converting_again_still_says_which_gun(self):
        picked = {'my_gun': {'weapon': 'w', 'from': 'x', 'name': 'My Gun', 'notes': []}, 'other': {'weapon': 'o', 'from': 'x', 'name': 'O', 'notes': []}}
        self.o.Place = lambda *a: types.SimpleNamespace(ff=self.t, gun=lambda k: self.t + '/guns/' + k)
        self.o.picks = lambda pl: {'guns': picked}
        self.o.add = lambda what, pl, lib, log: dict(picked['my_gun'])
        put(self.t, {'guns/my_gun/gun.json': '{}', 'guns/other/gun.json': '{}'})
        self.assertEqual(self.job('C:/a folder/My Gun'), {'r': ['my_gun']}, 'nothing new, but this is the one')
        self.assertEqual(self.job('my_gun'), {'r': ['my_gun']})
        self.o.add = lambda what, pl, lib, log: {'weapon': 'a', 'pack': 'smgs'}
        self.assertEqual(self.job('ak74u'), {'r': []}, 'a gun of the finished packs is not one of your own')

    def test_its_own_words(self):
        self.fail(ValueError('DSR 50 is not built. UV exceeds float16 limits.'))
        with self.assertRaises(A.Stop) as e:
            A.build_mine('dsr50', print)
        self.assertEqual(str(e.exception), 'DSR 50 is not built. UV exceeds float16 limits.')

    def approval(self, **j):
        put(self.t, {'data/authorization/owner_approval.json': json.dumps(j)})
        import bw_paths
        m = mock.patch.object(bw_paths, 'workbench', lambda: self.t)
        m.start()
        self.addCleanup(m.stop)

    def test_the_permission_has_ended(self):
        self.approval(authorized=True, expires_at='2020-12-24T12:30:39-05:00')
        before = K.read_bytes(self.t + '/data/authorization/owner_approval.json')
        self.fail(RuntimeError('refusing to execute the unverified linker or its DLL dependencies; package hashes do not establish trust'))
        with self.assertRaises(A.Stop) as e:
            A.build_mine('dl44', print)
        self.assertIn('Your permission to build ended on 24 December 2020, 12:30. Only you can renew it.', str(e.exception))
        self.assertNotIn('DLL', str(e.exception))
        self.assertEqual(K.read_bytes(self.t + '/data/authorization/owner_approval.json'), before, 'only read')
        self.fail(RuntimeError('Gaming Mode is on'))
        with self.assertRaises(A.Stop) as e:
            A.build_mine('dl44', print)
        self.assertIn('Gaming Mode', str(e.exception), 'another reason keeps its words')

    def test_the_permission_is_shown(self):
        self.approval(authorized=True, expires_at='2999-01-02T03:04:05-05:00')
        self.assertEqual(A.permission(), (True, 'You allowed building until 2 January 2999, 03:04. After that only you can renew it.'))
        self.approval(authorized=False, expires_at='2999-01-02T03:04:05-05:00')
        self.assertFalse(A.permission()[0])


class RealText(unittest.TestCase):
    """the real script and page, read only: a row off and on again gives back the same bytes"""
    def test_round_trip(self):
        root = r'C:\BO7 Kronos\cod25\kronos\mods'
        p, q = [os.path.join(root, a, *b.split('/')) for a, b in (A.SCRIPT, A.PAGE)]
        if not (os.path.isfile(p) and os.path.isfile(q)):
            self.skipTest('no game here')
        for path, lua, rows in ((p, False, A.script_rows), (q, True, A.page_rows)):
            t = K.read_bytes(path).decode('utf-8')
            r = rows(t)
            self.assertGreaterEqual(len(r), 87)
            for k in [k for k in r if r[k]['on']]:
                off = A.set_row(t, k, False, lua)
                self.assertEqual(len(off), len(t) + 8, k)
                self.assertFalse(rows(off)[k]['on'], k)
                self.assertEqual(A.set_row(off, k, True, lua), t, k)
            if lua:
                self.assertEqual(A.lua_ok(off), '')


class Converter(unittest.TestCase):
    """the gun converter runs as its own program"""

    def tools(self):
        import bw_paths
        me = os.path.join(bw_paths.workbench(), 'tools', 'bw_armory_core.py')
        if not os.path.isfile(me) or any(not os.path.isfile(os.path.join(os.path.dirname(me), n)) for n in ('own_weapon.py', 'custom_ff_core.py')):
            self.skipTest('needs the whole tools folder')

    def test_says_what_is_missing(self):
        self.tools()
        d, lines = tempfile.mkdtemp(prefix='armory_', dir=os.environ.get('BW_TEST_TMP') or None), []
        with self.assertRaises(A.Stop) as e:
            A.guns_job(['build'], d, lines.append)
        self.assertIn('no converted gun yet', str(e.exception))
        with self.assertRaises(A.Stop) as e:
            A.guns_job(['build', 'nothere'], d, lines.append)
        self.assertIn('Convert it again', str(e.exception))
        self.assertEqual(os.listdir(d), [])

    def test_not_through_the_stand_in_of_an_exe(self):
        import subprocess
        base = subprocess.Popen

        class Shim(base):
            _bw_shim = True

            def __init__(self, *a, **k):
                raise AssertionError('went through the stand-in')
        subprocess.Popen = Shim
        try:
            self.assertEqual(A._popen([sys.executable, '-c', 'pass']).wait(30), 0)
        finally:
            subprocess.Popen = base


class Real(unittest.TestCase):
    """12-24: the card says what is there, not what the tool once thought"""
    def test_script_has(self):
        t = '\n'.join(('    level.bw_rg_aka["aa_f"] = #"x";', '    level.bw_rg_aka["bb_r"] = #"y";', 'bw_mv_gun(key)', '{', '    if (key == "aa" || key == "cc")', '    {', '        return;', '    }', '}',
                       'other(key)', '{', '    if (key == "dd")', '    {', '    }', '}', ''))
        self.assertEqual(A.script_has(t), ({'aa'}, {'aa', 'cc'}))
        self.assertEqual(A.script_has(t.replace('\n', '\r\n')), ({'aa'}, {'aa', 'cc'}))
        self.assertEqual(A.script_has('nothing'), (set(), set()))

    def test_moves_file(self):
        """12-24: the moves went from the script into kronos/blackwing_gun_moves/moves.json"""
        import tempfile
        d = tempfile.mkdtemp(dir=os.environ.get('BW_TEST_TMP') or None); p = os.path.join(d, 'moves.json')
        with open(p, 'w', encoding='utf-8') as f:
            json.dump({'dvars': {}, 'values': {'g_aa': 'r 0 1 f 0 1', 'g_bb': '', 'g_cc': 'r 0', 'r_0_0': '0 0', 'g_dd': 7}}, f)
        self.assertEqual(A.moves_file_has('x = bw_mv_get("g_" + key);', p), {'aa'})
        self.assertEqual(A.moves_file_has('a script that does not read the file', p), set())
        self.assertEqual(A.moves_file_has('bw_mv_get(', os.path.join(d, 'none.json')), set())
        with open(p, 'w', encoding='utf-8') as f:
            f.write('{broken')
        self.assertEqual(A.moves_file_has('bw_mv_get(', p), set())
        with open(p, 'w', encoding='utf-8') as f:
            f.write('[1]')
        self.assertEqual(A.moves_file_has('bw_mv_get(', p), set())

    def test_has(self):
        a = A.Armory.__new__(A.Armory)
        g = {'state': 'in', 'on': [1], 'kind': 'a', 'hands': True, 'sound': True, 'fx': True, 'moves': True}
        for change, want in (({}, ['hands OK', 'sound OK', 'fx OK', 'moves OK']), ({'hands': False, 'sound': False, 'fx': False, 'moves': False}, ['no hands yet', 'no sound yet', 'no fx yet']),
                             ({'kind': 'm', 'moves': False}, ['hands OK', 'sound OK']), ({'state': 'none'}, []), ({'state': 'ready', 'on': [], 'sound': False, 'moves': False}, ['hands OK', 'no sound yet'])):
            a.guns = {'x': {**g, **change}}
            self.assertEqual(a.has('x'), want)


if __name__ == '__main__':
    unittest.main()
