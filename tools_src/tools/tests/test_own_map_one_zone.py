"""KINO-ZONE-ONE-006: bo3_own_map --only-zone / --cap (default unchanged, staging only)."""
import os, sys, unittest
from types import SimpleNamespace as NS
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bo3_own_map as M  # noqa: E402

R = {'pieces': [{'folder': 'bw_own_theater_00', 'ring': 0}, {'folder': 'bw_own_theater_01', 'ring': 0}, {'folder': 'bw_own_theater_08', 'ring': 1}],
     'build': {'gain': 4.0, 'sky': 12, 'glow': 0.01, 'lift': 0.8}}


class OneZone(unittest.TestCase):
    def test_refuses_default_out_and_kronos(self):
        for out in (M.OUT, r'C:\BO7\kronos\mods'):
            with self.assertRaises(SystemExit):
                M.main(['zm_theater', '--only-zone', 'bw_own_theater_01', '--out', out])

    def test_builds_only_that_zone_with_recorded_settings(self):
        o = NS(only_zone='bw_own_theater_01', gain=0, sky=0, glow=0, lift=0, relight=False)
        with mock.patch.object(M, 'one_piece') as op:
            self.assertEqual(M.one_zone(o, R), 'bw_own_theater_01')
        self.assertEqual(op.call_count, 1)
        self.assertEqual(op.call_args[0][3]['folder'], 'bw_own_theater_01')
        self.assertEqual((o.gain, o.sky, o.glow, o.lift), (4.0, 12, 0.01, 0.8))

    def test_unknown_zone(self):
        with mock.patch.object(M, 'one_piece'), self.assertRaises(SystemExit):
            M.one_zone(NS(only_zone='nope', gain=0), R)

    def test_cap_default_unchanged(self):
        seen = {}
        fake = NS(build=lambda *a, **k: seen.setdefault('cap', a[8]))
        o = NS(out='x', map='zm_theater', gain=1, lift=1, sky=1)
        r = {'sky': {'picture': None}, 'title': 't', 'pieces': [1], 'host': 'h'}
        p = {'folder': 'f', 'box': [0, 0, 0, 1, 1, 1], 'tris': 1, 'detail': 0, 'ring': 0}
        with mock.patch.dict(sys.modules, {'bo3_map_room_to_ff': fake}), mock.patch.object(M, 'shine'), \
             mock.patch.object(M, 'glb_of', return_value='g'), mock.patch.object(M, 'center', return_value=[0, 0, 0]), \
             mock.patch.object(M, 'moving', return_value=()), mock.patch.object(M, 'rooms_map'):
            M.one_piece(o, r, 0, p, only=True)
            self.assertEqual(seen['cap'], 512)
            seen.clear(); o.cap = 1024
            M.one_piece(o, r, 0, p, only=True)
            self.assertEqual(seen['cap'], 1024)


if __name__ == '__main__':
    unittest.main()
