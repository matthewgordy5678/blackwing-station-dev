"""Tests of "My tools" on a small fake game folder. Never touches the real one.   py -3.12 -B test_bw_in_game.py"""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bw_in_game as I  # noqa: E402
import bw_tool_landing as T  # noqa: E402
import kronos_merge_core as K  # noqa: E402
import test_kronos_merge_core as M  # noqa: E402
from test_kronos_merge_core import js, put  # noqa: E402

SRC = '#using x;\nautoexec bw_gums_go()\n{\n}\n'


class InGame(M.Base):
    def setUp(self):
        super().setUp()
        put(self.mods, {'blackwing_menu/mod.json': js(), 'blackwing_menu/gsc_src/gums.gsc': SRC, 'blackwing_menu/gsc_src/lost.gsc': 'autoexec bw_lost()\n{\n}\n',
                        'blackwing_menu/scripts/core.gsc': '// all\n' + SRC})
        self.table = {'a': ('the gums', 'gsc', 'gums.gsc'), 'b': ('lost', 'gsc', 'lost.gsc'), 'c': ('off thing', 'mod', 'off_mod'), 'd': ('no thing', 'mod', 'nowhere'), 'e': ('help', 'none', '')}
        for p in (mock.patch.object(T, 'TABLE', self.table), mock.patch.object(I, '_names', lambda: {}), mock.patch.object(I, 'scripts_waiting', lambda g: self.wait)):
            p.start()
            self.addCleanup(p.stop)
        self.wait = []

    def state(self):
        return {r['id']: r for r in I.look(self.g)['rows']}

    def switch(self, **k):
        self.g.switch(k)

    def pack(self, name, pts=10, on=False, **k):
        put(self.mods, {name + '/mod.json': js(zone_maps=['zm_sat_firefly'], **k), name + '/mod.ff': 'x', name + '/bw_models.json': json.dumps({'models': [{'verts': pts}]})})
        self.switch(**{name: on})

    def test_states(self):
        s = self.state()
        self.assertEqual([s[k]['state'] for k in 'abcde'], ['on', 'missing', 'off', 'missing', 'helper'])
        self.assertIn('not in a script of the game yet', s['b']['words'])
        self.assertEqual(I.look(self.g)['todo'], ['off_mod'])

    def test_a_switched_off_mod_is_not_in_the_game(self):
        self.switch(blackwing_menu=False)
        self.assertEqual(self.state()['a']['state'], 'off')

    def test_looking_changes_nothing(self):
        a = self.tree()
        I.look(self.g)
        self.assertEqual((a, self.first), (self.tree(), open(self.json, 'rb').read()))

    def test_put_in_and_undo(self):
        a = self.tree()
        r = I.put_in(self.g, ['off_mod'], log=lambda *_: None)
        self.assertTrue(self.g.on('off_mod'))
        self.assertEqual(I.look(self.g)['todo'], [])
        self.assertIn(r['id'], [x['id'] for x in K.receipts(self.g, False)])
        K.undo(self.g, r['id'], lambda *_: None)
        self.assertEqual((a, self.first), (self.tree(), open(self.json, 'rb').read()))

    def test_undo_takes_a_new_line_out_again(self):
        self.table['c'] = ('p', 'mod', 'p1')
        self.pack('p1')
        before = open(self.json, 'rb').read()
        K.undo(self.g, I.put_in(self.g, ['p1'], log=lambda *_: None)['id'], lambda *_: None)
        self.assertEqual(before, open(self.json, 'rb').read())

    def test_one_pack_of_a_map_is_never_switched_on_alone(self):
        self.table['c'] = ('own maps', 'mod', 'bw_own_theater_out')
        for n in ('bw_own_theater_out', 'bw_own_theater_00', 'bw_own_theater_coll2d', 'bw_own_theater_guns_02'):
            self.pack(n)
        self.assertEqual(I.look(self.g)['todo'], [])
        self.assertEqual(self.state()['c']['state'], 'off')
        self.assertIn('part of a whole map', self.state()['c']['why'])
        with self.assertRaises(K.Stop):
            I.put_in(self.g, ['bw_own_theater_out'], log=lambda *_: None)
        self.pack('bw_own_battlefront_outbreak_floor', on=True)              # an other map is in: the part of this tool is in the game
        self.assertEqual(self.state()['c']['state'], 'on')

    def test_game_open(self):
        self.busy = 'BO7'
        with self.assertRaises(K.Stop):
            I.put_in(self.g, ['off_mod'], log=lambda *_: None)
        self.assertEqual(self.first, open(self.json, 'rb').read())

    def test_full_map_says_so(self):
        for i in range(14):
            self.pack('p%d' % i, on=True)
        self.pack('extra')
        self.table['c'] = ('x', 'mod', 'extra')
        s = self.state()['c']
        self.assertIn('Ashes is full: 14 of 14', s['why'])
        self.assertEqual(I.look(self.g)['todo'], [])
        with self.assertRaises(K.Stop):
            I.put_in(self.g, ['extra'], log=lambda *_: None)

    def test_two_that_only_fit_alone(self):
        for i in range(13):
            self.pack('p%d' % i, on=True)
        self.pack('x1')
        self.pack('x2')
        self.table.update(c=('x', 'mod', 'x1'), d=('y', 'mod', 'x2'))
        r = I.look(self.g)
        self.assertEqual(r['todo'], ['x1'])
        self.assertIn('together', next(x for x in r['rows'] if x['id'] == 'd')['why'])

    def test_too_many_points(self):
        self.pack('big', K.POINTS + 1)
        self.table['c'] = ('x', 'mod', 'big')
        self.assertIn('too many models', self.state()['c']['why'])

    def test_whole_map_needs_and_clash_stay_off(self):
        put(self.mods, {'m1/mod.json': js(own_map=True), 'm2/mod.json': js(requires=['nope']), 'm3/mod.json': js(), 'm3/scripts/zm_old.gsc': 'z'})
        self.switch(m1=False, m2=False, m3=False)
        self.table = self.table.copy()
        with mock.patch.object(T, 'TABLE', {k: ('x', 'mod', k) for k in ('m1', 'm2', 'm3')}):
            r = I.look(self.g)
        w = {x['id']: x['why'] for x in r['rows']}
        self.assertIn('whole map', w['m1'])
        self.assertIn('nope', w['m2'])
        self.assertIn('(zm_old)', w['m3'])
        self.assertEqual(r['todo'], [])

    def test_one_pack_of_a_set_is_enough(self):
        self.pack('bw_own_theater_out')
        self.pack('bw_own_prototype_out', on=True)
        self.table['c'] = ('x', 'mod', 'bw_own_theater_out')
        self.assertEqual(self.state()['c']['folders'], ['bw_own_prototype_out'])

    def test_scripts(self):
        import types
        calls = []
        b = types.ModuleType('gsc_bundle')
        b.install = lambda: (calls.append(1), self.answer)[1]
        self.wait = ['gums.gsc changed']
        with mock.patch.dict(sys.modules, {'gsc_bundle': b}):
            self.answer = {'ok': False}
            with self.assertRaises(K.Stop):
                I.put_in(self.g, ['off_mod'], True, lambda *_: None)
            self.assertEqual(self.first, open(self.json, 'rb').read())
            self.answer = {'ok': True, 'backup': 'b1'}
            self.assertEqual(I.put_in(self.g, ['off_mod'], True, lambda *_: None)['scripts'], 'b1')
        self.assertEqual(len(calls), 2)
        self.wait = None
        with self.assertRaises(K.Stop):
            I.put_in(self.g, [], True, lambda *_: None)


del M.Base                                                                # only the tests of this file run here
if __name__ == '__main__':
    unittest.main()
