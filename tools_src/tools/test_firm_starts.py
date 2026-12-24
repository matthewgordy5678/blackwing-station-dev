"""The start places of a new map stand on its floor (One-Click). No game, no linker.   py -3.12 -B test_firm_starts.py [folder that holds map_port]"""
import os
import sys
import types
import unittest

ROOT = os.path.abspath(sys.argv.pop(1)) if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]) else os.path.dirname(os.path.abspath(__file__))
TOOLS = os.environ.get('BW_TOOLS') or (ROOT if os.path.isfile(os.path.join(ROOT, 'bw_gsc_pts.py')) else 'C:/BO7 Kronos/blackwing_bo7_prototype/tools')
STAGED = os.path.join(os.path.dirname(TOOLS), 'staged', 'own_levels_1224', 'tool', 'own_level')
sys.path[:0] = [ROOT, os.path.join(TOOLS, 'own_level'), STAGED, TOOLS]
from map_port import gate
Z = 'level.bw_kia_z'
TEXT = '''bw_m9_set()
{
    level.bw_kib_o = (1000, level.bw_kia_z - 2000, 500);
    level.bw_m_start = (10, level.bw_kia_z, 14);
    level.bw_m_starts[level.bw_m_starts.size] = (10, level.bw_kia_z, 14);
    level.bw_m_starts[level.bw_m_starts.size] = (100, level.bw_kia_z - 50, 14);
    level.bw_m_tele = (10, level.bw_kia_z, 14);
}

bw_m9_pts0()
{
    bw_a_pt("0,0,0,1|100,0,0,0,2|200,0,20,1");
}
'''
E = types.SimpleNamespace(tools=TOOLS)


class Starts(unittest.TestCase):
    def go(self, floor):
        return gate.firm_starts(E, TEXT, 'x', measure=lambda pts: [floor(p) for p in pts])

    def test_good_ones_stay(self):
        self.assertEqual(self.go(lambda p: 0), (TEXT, []))

    def test_a_hole_goes_to_the_nearest_firm_point(self):
        t, moved = self.go(lambda p: None if p[0] == 10 else p[2] if p[0] == 200 else 0)
        self.assertEqual(moved, [((10.0, 0.0, 14.0), (0.0, 0.0, 14))])
        self.assertEqual(t.count('(%s, %s, 14)' % (Z, Z)), 3)             # start, first spot and the way back from the teleporter
        self.assertIn('= (100, level.bw_kia_z - 50, 14);', t)

    def test_never_two_on_one_place(self):
        t, moved = self.go(lambda p: None if p[2] == 14 else p[2])
        self.assertEqual(len({p for _q, p in moved}), 2)

    def test_height(self):
        t, moved = self.go(lambda p: 27 if p[0] == 100 else 0)            # its feet were in the floor
        self.assertEqual(moved, [((100.0, -50.0, 14.0), (100.0, -50.0, 41))])

    def test_nothing_can_be_measured(self):
        self.assertEqual(gate.firm_starts(E, TEXT, 'x', measure=lambda pts: None), (TEXT, []))


if __name__ == '__main__':
    unittest.main()
