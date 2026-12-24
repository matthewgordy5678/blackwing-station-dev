"""the red line of the map tool when the game has no room: plain words, and only advice that really helps"""
import json, os, sys, types, unittest
from unittest import mock
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = HERE if os.path.isdir(os.path.join(HERE, 'own_map')) else os.path.join(HERE, '..', '..', 'tools')
sys.path.insert(0, TOOLS)
import map_port
if os.path.isfile(os.path.join(HERE, 'map_port', 'gate.py')):
    map_port.__path__.insert(0, os.path.join(HERE, 'map_port'))
from map_port import gate
import gsc_pool_check as Q
OURS = {('blackwing_own_maps', 'zm_blackwing_own_maps.gsc'): 1_470_747}


class Words(unittest.TestCase):
    def say(self, installed, ours=OURS, titles={}):
        have = [(m, m + '.gsc', m) for m in installed]
        E = types.SimpleNamespace(tools=TOOLS, kronos='nowhere', mods='nowhere')
        jread = lambda p, d=None: {'name': 'Blackwing Imported Map: %s (Battlefront II 2005) (ready)' % titles[os.path.basename(os.path.dirname(p))]}
        with mock.patch.object(Q, 'load_order', lambda k, on, off: [q for q in have if q[0] not in off]), mock.patch.object(Q, '_mods_enabled', lambda k: {}), \
                mock.patch.object(Q, 'compiled_size', lambda p: (installed[p], 'db')), mock.patch.object(gate.V, 'jread', jread):
            rows, _m = gate.memory(E, {}, ours)
        return rows[0]

    TITLES = {'blackwing_import_a': 'Tantive IV', 'blackwing_import_b': 'Naboo Jedi Temple'}

    def test_fits(self):
        self.assertTrue(self.say({'blackwing_menu': 1000})['ok'])

    def test_one_map_out_is_enough(self):
        r = self.say({'rest': 2_500_000, 'blackwing_import_a': 700_000, 'blackwing_import_b': 100_000}, titles=self.TITLES)
        self.assertFalse(r['ok'])
        self.assertIn('pick Tantive IV in the list, press "Take it out"', r['text'])
        self.assertNotIn('Naboo', r['text'])

    def test_two_maps_out(self):
        r = self.say({'rest': 2_700_000, 'blackwing_import_a': 700_000, 'blackwing_import_b': 100_000}, titles=self.TITLES)
        self.assertIn('pick Tantive IV and then Naboo Jedi Temple in the list', r['text'])

    def test_shangri_la_1224(self):
        """7 KB too much, also without the look-alike maps: no advice that does not help"""
        r = self.say({'rest': 2_730_126, 'blackwing_import_a': 700_000}, titles=self.TITLES)
        self.assertIn('about 7 KB too big, also with Tantive IV taken out', r['text'])
        self.assertNotIn('What you can do', r['text'])

    def test_too_many_scripts(self):
        r = self.say({'m%02d' % i: 8 for i in range(64)}, {('x', 'x.gsc'): 8})
        self.assertIn('takes 64 scripts', r['text'])


if __name__ == '__main__':
    unittest.main()
