"""A map goes in on a level of its own, a third one makes one of two go off, and out again. Made-up Kronos folder; no game, no linker, no compiler.
Run: py -3.12 -B tools/test_ownhost.py"""
import json, os, sys, unittest
import test_bw_one_click as T
from map_port import env, gsc, install as I, menu, ownhost as H, zones as Z
J = json.dumps
ENGINE = T.SCRIPT.replace('bw_m_load()', '''bw_m_host()
{
    if (isdefined(level.bw_own) && level.bw_own == "zm_theater")
    {
        return "zm_sat_ruby";
    }
    return "zm_sat_firefly";
}

bw_x_say(a, b)
{
}

bw_own_go()
{
    bw_x_say("a_start", "script runs");
}

bw_m_load()''', 1)
ROW = {'level': 'zm_bw_test', 'short': 'test', 'title': 'Test Map', 'pen': [100, -200, 0]}


class Own(unittest.TestCase):
    def setUp(self):
        d = self.d = T.new('own')
        self.E = E = env.Env(game=d, work=d + '/work', tools=T.TOOLS, receipts=d + '/receipts', busy=lambda: [])
        self.map = gsc.map_text('zm_test', 4, T.DATA, T.RECIPE, 'bw_own_test_coll', [497, 498], 6).replace('_set()\n{\n', '_set()\n{\n    level.bw_m_title = "ZMTEST";\n', 1)
        env.write(E.script, ENGINE); env.write(E.gscc, 'old'); w = lambda p, t: env.write(os.path.join(E.mods, p), t)
        t = T.MENU
        for n, own in (('one', 'zm_one'), ('two', 'zm_two')):
            t = menu.add_row(t, own, 'Map ' + n, 'BO3', T.TOOLS)
            w('bw_own_level_%s/mod.json' % n, J({'own_map': {'name': 'zm_bw_' + n, 'display_name': 'Map ' + n}}))
            w('bw_own_level_%s/lua/a_post.lua' % n, 'x = ";bwown=%s;"' % own)
            w('bw_own_%s_00/mod.ff' % n, 'rooms'); w('bw_own_%s_00/mod.json' % n, J({'zone_maps': ['zm_bw_' + n]}))
        env.write(E.menu, t)
        w('bw_box_bo3/mod.ff', 'box'); w('bw_box_bo3/mod.json', J({'zone_maps': ['zm_sat_hornet', 'zm_sat_ruby', 'zm_bw_one', 'zm_bw_two']}))
        w('bw_own_kino_00/mod.ff', 'k'); w('bw_own_kino_00/mod.json', J({'zone_maps': ['zm_sat_ruby']}))
        w('stock_mod_zones/mod.json', J({'version': '4.51'}))
        on = ['bw_own_level_one', 'bw_own_level_two', 'bw_own_one_00', 'bw_own_two_00', 'bw_box_bo3', 'bw_own_kino_00', 'blackwing_menu', 'blackwing_own_maps', 'stock_mod_zones']
        env.write(E.mods_json, J({'enabled': {k: True for k in on}}, indent=4) + '\n')
        lv = d + '/level/level/'
        env.write(lv + 'mod.json', J({'own_map': {'name': 'zm_bw_test', 'display_name': 'Test Map'}})); env.write(lv + 'pbg_exposure.txt', 'x'); env.write(lv + 'map/zm_bw_test.ff', 'level')
        for f in ('bw_own_test_00', 'bw_own_test_coll', 'bw_net_test'):
            env.write(d + '/out/%s/mod.ff' % f, f); env.write(d + '/out/%s/mod.json' % f, J({'zone_maps': ['zm_sat_firefly'] if 'net' not in f else ['zm_bw_test']}))
        self.dirs = {f: d + '/out/' + f for f in ('bw_own_test_00', 'bw_own_test_coll')}
        self.before = self.state()

    def state(self):
        return {os.path.relpath(os.path.join(a, f), self.E.kronos): env.sha(os.path.join(a, f)) for a, _b, fs in os.walk(self.E.kronos) for f in fs}

    def js(self, f):
        return env.jread(os.path.join(self.E.mods, f, 'mod.json'))

    def on(self, f):
        return menu.switches(env.read(self.E.mods_json))['enabled'].get(f)

    def package(self, pick=lambda q, o: 'zm_bw_two'):
        s = gsc.insert(ENGINE, 'zm_test', self.map); m = menu.add_row(env.read(self.E.menu), 'zm_test', 'Test Map', 'BO3', T.TOOLS)
        self.p = p = H.plan(self.E, 'zm_test', 'Test Map', {'own_name': 'zm_bw_test', 'folder': self.d + '/level', 'row': {'zm_test': ROW}}, {'ok': True, 'switch': 'bw_net_test', 'folder': self.d + '/out/bw_net_test'},
                            self.dirs, 'bw_own_test_coll', {I.MENU: m}, {}, s, pick)
        g = self.d + '/new.gscc'; env.write(g, 'new'); dst = self.d + '/pkg%d' % len(os.listdir(self.d))
        I.make(self.E, 'zm_test', 'Test Map', dst, {I.MENU: m, I.SCRIPT: p['script'], **p['texts']}, p['dirs'], p['images'], p['switches'], [{'group': 'x', 'ok': True, 'must': True, 'text': 'ok'}], g, host=p['level'], own=p['level'], kept=p['kept'])
        return dst

    def put(self):
        return I.install(self.E, self.package(), lambda q: True, lambda *a: None)

    def out(self, n='zm_test'):
        return I.undo(self.E, n, lambda q: True, lambda *a: None)

    def test_in(self):
        self.put()
        self.assertEqual({v['level']: v['on'] for v in H.levels(self.E)}, {'zm_bw_one': True, 'zm_bw_two': False, 'zm_bw_test': True})
        self.assertEqual(self.js('bw_box_bo3')['zone_maps'], ['zm_sat_hornet', 'zm_sat_ruby', 'zm_bw_one', 'zm_bw_test'])
        self.assertEqual((self.js('bw_own_test_00')['zone_maps'], self.on('bw_own_test_00'), self.on('bw_net_test'), self.on('bw_own_two_00')), (['zm_bw_test'], True, True, False))
        self.assertFalse(os.path.exists(os.path.join(self.E.mods, 'bw_own_test_coll')))            # the old floor would lie in the level twice
        self.assertTrue(self.on('bw_own_kino_00'))                                                 # a map on a BO7 map is not in the way
        r = menu.rows(env.read(self.E.menu), T.TOOLS)
        self.assertTrue('zm_test' in r and 'zm_one' in r and 'zm_two' not in r)
        self.assertIn('on a map of its own.', env.read(self.E.menu))
        s = env.read(self.E.script)
        for q in ('return "zm_bw_test";', 'level.bw_m_hsp = (100, level.bw_kia_z - 200, level.bw_kia_z);', 'level.bw_m_title = "TEST MAP";'):
            self.assertEqual(s.count(q), 1, q)

    def test_out_is_as_before(self):
        self.put(); self.out(); now = self.state()
        self.assertEqual({k: v for k, v in now.items() if k in self.before and k != 'mods.json'}, {k: v for k, v in self.before.items() if k != 'mods.json'})
        self.assertEqual([self.on(f) for f in ('bw_own_level_two', 'bw_own_two_00', 'bw_own_level_test', 'bw_own_test_00', 'bw_net_test')], [True, True, False, False, False])

    def test_out_when_others_worked_there(self):
        self.put()
        for p, add in ((self.E.menu, '-- more\n'), (self.E.script, '// more\n')):
            env.write(p, env.read(p) + add)
        j = self.js('bw_box_bo3'); env.write(os.path.join(self.E.mods, 'bw_box_bo3', 'mod.json'), J(dict(j, note=1)))
        self.out(); r = menu.rows(env.read(self.E.menu), T.TOOLS); s = env.read(self.E.script)
        self.assertTrue('zm_two' in r and 'zm_test' not in r); self.assertTrue(s.endswith('// more\n') and 'zm_bw_test' not in s and 'zm_test' not in s)
        self.assertEqual(self.js('bw_box_bo3')['zone_maps'], ['zm_sat_hornet', 'zm_sat_ruby', 'zm_bw_one'])

    def test_change_and_change_back(self):
        self.put(); say = []
        r = H.swap_in(self.E, 'zm_two', lambda q: True, lambda q, o: say.append(o) or 'zm_bw_test', lambda *a: None)
        self.assertEqual(r['state'], 'installed'); self.assertEqual(sorted(k for k, _t in say[0]), ['zm_bw_one', 'zm_bw_test'])
        self.assertEqual({v['level']: v['on'] for v in H.levels(self.E)}, {'zm_bw_one': True, 'zm_bw_two': True, 'zm_bw_test': False})
        self.assertEqual(self.js('bw_box_bo3')['zone_maps'], ['zm_sat_hornet', 'zm_sat_ruby', 'zm_bw_one', 'zm_bw_two'])
        H.swap_in(self.E, 'zm_test', lambda q: True, lambda q, o: 'zm_bw_one', lambda *a: None)
        self.assertEqual({v['level']: v['on'] for v in H.levels(self.E)}, {'zm_bw_one': False, 'zm_bw_two': True, 'zm_bw_test': True})
        r = menu.rows(env.read(self.E.menu), T.TOOLS); self.assertTrue('zm_test' in r and 'zm_two' in r and 'zm_one' not in r)

    def test_no_choice_changes_nothing(self):
        with self.assertRaises(env.Stop):
            self.package(lambda q, o: None)
        self.assertEqual(self.state(), self.before)

    def test_three_at_a_time_is_refused_at_the_install(self):
        p = self.package(); h = env.jread(p + '/KRONOS_HANDOFF.json'); h['switches'].pop('bw_own_level_two'); env.jwrite(p + '/KRONOS_HANDOFF.json', h)
        with self.assertRaises(env.Stop):
            I.install(self.E, p, lambda q: True, lambda *a: None)
        self.assertEqual({k: v for k, v in self.state().items()}, self.before)

    def test_broken_half_way_goes_back(self):
        p = self.package(); old, n = I._put, []
        def bad(a, b):
            n.append(b)
            if len(n) == 5: raise OSError('disk')
            return old(a, b)
        I._put = bad
        try:
            with self.assertRaises(env.Stop):
                I.install(self.E, p, lambda q: True, lambda *a: None)
        finally:
            I._put = old
        self.assertEqual({k: v for k, v in self.state().items() if k in self.before}, self.before)

    def test_by_hand_is_left_alone(self):
        self.assertEqual(H.by_hand(self.E, 'zm_two')['level'], 'zm_bw_two'); self.put(); self.assertIsNone(H.by_hand(self.E, 'zm_test'))

    def test_script(self):
        s = gsc.insert(ENGINE, 'zm_test', self.map); a = H.script_in(self.E, s, 'zm_test', ROW)
        kino = self.map.replace('bw_m4_', 'bw_m5_').replace('zm_test', 'zm_more')
        s2 = gsc.insert(a, 'zm_more', kino); two = H.script_in(self.E, s2, 'zm_more', dict(ROW, level='zm_bw_more', pen=[7, 8, 9]))
        self.assertEqual(two.count('bw_lvl_on()\n{'), 1); self.assertIn('return "zm_bw_more";', two); self.assertIn('return "zm_bw_test";', two)
        self.assertEqual(H.script_out(two, 'zm_more'), s2)                     # exactly the text from before
        self.assertEqual(H.script_in(self.E, two, 'zm_more', dict(ROW, level='zm_bw_more', pen=[7, 8, 9])), two)
        self.assertEqual(H.host_of(two, 'zm_theater'), 'zm_sat_ruby'); self.assertEqual(H.host_of(two, 'zm_test'), 'zm_sat_firefly')

    def test_switch_plan_leaves_other_hosts(self):
        self.assertEqual(Z.switch_plan(self.E.mods, {}, 'zm_x', [], 'zm_sat_firefly').get('bw_own_kino_00'), None)
        self.assertIs(Z.switch_plan(self.E.mods, {}, 'zm_x', [], 'zm_sat_ruby')['bw_own_kino_00'], False)


class Loader(unittest.TestCase):
    def test_places_are_read_from_the_loader(self):
        d = T.new('places'); E = env.Env(game=d, work=d + '/work', tools=T.TOOLS, receipts=d + '/receipts', busy=lambda: [])
        self.assertEqual(H.places(E), 64)
        for tail, n in ((b'\x83\xfa\x40', 64), (b'\x83\xfa\x7f', 127), (b'\x90\x90\x7f', 64), (b'\x83\xfa\x05', 64), (b'', 64)):
            os.makedirs(d + '/cod25', exist_ok=True)
            with open(d + '/cod25/d3dcompiler_47.dll', 'wb') as f:
                f.write(b'x' * H.CAP_AT + tail)
            self.assertEqual(H.places(E), n)

    def test_measuring_scripts_make_room(self):
        from map_port import gate
        d = T.new('probes'); E = env.Env(game=d, work=d + '/work', tools=T.TOOLS, receipts=d + '/receipts', busy=lambda: [])
        for f in gate.PROBES:
            env.write(os.path.join(E.mods, f, 'scripts', f + '.gscc'), 'x' * 3000)
        env.write(E.mods_json, J({'enabled': {f: True for f in gate.PROBES}}))
        full = lambda n: gate.make_room(E, {}, {('own', 'a.gsc'): 4 * 2 ** 20 - n})
        self.assertEqual([full(n)[2] for n in (9000, 4000, 500)], [{}, {'bw_perf_probe': False}, {'bw_perf_probe': False, 'bw_zlog': False}])
        self.assertTrue(all(gate.passed(full(n)[0]) for n in (9000, 4000, 500)))
        rows, _m, off = full(-100)
        self.assertEqual((gate.passed(rows), off), (False, {}))


if __name__ == '__main__':
    unittest.main()
