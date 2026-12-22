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
'''
LUA = '''-- page
do
  local GUNS = {
%s  }
  local TITLE = { own = "X", }
  return GUNS
end
'''


def put(root, files):
    for n, d in files.items():
        p = os.path.join(root, n)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f:
            f.write(d if isinstance(d, bytes) else d.encode())


def pack(folder, guns, maps=None, body=''):
    ms = [{'name': 'bw_g_' + k, 'verts': v} for k, v in guns.items()] + [{'name': 'bw_v_%s_a' % k, 'verts': 10} for k in guns]
    j = {'name': folder, 'requires': ['stock_mod_zones']}
    if maps:
        j['zone_maps'] = maps
    return {folder + '/mod.json': json.dumps(j), folder + '/mod.ff': 'kmod_%s|%s' % (folder, body), folder + '/bw_models.json': json.dumps({'models': ms})}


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
                        **pack('bw_own_theater_guns', {'aa': 100, 'aa2': 50}, A.GUN_MAPS), **pack('bw_own_theater_guns2', {'cc': 300}, A.GUN_MAPS)})
        put(self.built, {**pack('bw_guns_rifles', {'bb': 1000, 'dd': 1000, 'aa': 5}), **pack('bw_own_guns_1', {'my_gun': 20})})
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
        self.do('remove', 'aa')
        self.assertFalse(self.a.game.on('bw_guns_rifles'), 'its last gun is out: the pack goes off')
        for _ in range(4):
            self.do('undo')
        self.assertEqual(self.tree(), self.before)
        with self.assertRaises(A.Stop):
            self.do('undo')

    def test_only_the_maps_with_room(self):
        put(self.mods, pack('heavy', {'zz': 8_099_000}, [A.GUN_MAPS[0]]))
        self.a.refresh()
        p = self.a.plan('bb')
        self.assertEqual(p['steps'][0][2], A.GUN_MAPS[1:])
        self.assertIn('No room on Ashes', p['say'][-1])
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


if __name__ == '__main__':
    unittest.main()
