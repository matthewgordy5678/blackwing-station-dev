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

    def test_a_far_spot_goes_to_its_own_nearest_point(self):
        """more than 200 walk points lie nearer to the first player than to the spot over a hole (review of PR 6)"""
        text = TEXT.replace('(100, level.bw_kia_z - 50, 14)', '(9000, level.bw_kia_z, 14)').replace(
            'bw_a_pt("0,0,0,1|100,0,0,0,2|200,0,20,1");', 'bw_a_pt("%s");' % '|'.join('%d,0,0,%s' % (i * 30, ','.join(str(n) for n in (i - 1, i + 1) if 0 <= n <= 300)) for i in range(301)))
        _t, moved = gate.firm_starts(E, text, 'x', measure=lambda pts: [None if p[0] > 8900 else 0 for p in pts])
        self.assertEqual(moved, [((9000.0, 0.0, 14.0), (8880.0, 0.0, 14))])

    def test_height(self):
        t, moved = self.go(lambda p: 27 if p[0] == 100 else 0)            # its feet were in the floor
        self.assertEqual(moved, [((100.0, -50.0, 14.0), (100.0, -50.0, 41))])

    def test_nothing_can_be_measured(self):
        self.assertEqual(gate.firm_starts(E, TEXT, 'x', measure=lambda pts: None), (TEXT, []))

    def test_no_place_left_stops_the_map(self):
        t, _moved = self.go(lambda p: None)
        rows = gate.starts(E, t, 'x', measure=lambda pts: [None for _p in pts])
        self.assertTrue(rows[0]['must'])
        self.assertFalse(rows[0]['ok'])
        self.assertIn('0 of 2', rows[0]['text'])
        self.assertTrue(gate.starts(E, TEXT, 'x', measure=lambda pts: [0 for _p in pts])[0]['ok'])
        self.assertFalse(gate.starts(E, TEXT, 'x', measure=lambda pts: None)[0]['ok'])

    def test_wrong_height_is_no_hole(self):
        """through the real wrapper: the floor 25 under or 20 over a start place moves it up or down only; a floor 70 under it is another floor"""
        import bw_coll_standings as S
        was = S.measure
        try:
            for off, want in ((-25, (10.0, 0.0, 3)), (20, (10.0, 0.0, 48)), (-70, (0.0, 0.0, 14))):
                def fake(ff, pts, at, tol=18, diagnose_failures=True, off=off):
                    rows = [{'world': [p[0] + at[0], p[1] + at[1], p[2] + at[2]], 'floor': (p[2] + off if p[0] == 10 else 0 if p[0] in (0, 100) else p[2]) + at[2]} for p in pts]
                    return {'cannot_assess': False, 'rows': rows}
                S.measure = fake
                self.assertEqual(dict(gate.firm_starts(E, TEXT, 'x')[1])[(10.0, 0.0, 14.0)], want)
        finally:
            S.measure = was


if __name__ == '__main__':
    unittest.main()
