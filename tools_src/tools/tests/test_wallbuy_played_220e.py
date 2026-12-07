"""WALLBUY-PLAYED-220E: Mustafar regen leaves out wall-buys that the played ff never had (083 played-ff list is the truth)."""
import json, os, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
import bo3_map_to_bo7 as M

PLAYED = {'ar_cqb', 'ar_famas', 'ar_marksman', 'ar_peacekeeper', 'ar_standard', 'pistol_burst', 'shotgun_pump',
          'smg_ppsh', 'smg_standard', 'smg_thompson', 'smg_versatile'}   # played ff map_ents, 13 walls / 11 weapons


class T(unittest.TestCase):
    def test_mustafar_played_list(self):
        self.assertEqual(M.played_walls('mustafar'), PLAYED)

    def test_export_only_walls_left_out(self):
        p = M.played_walls('mustafar')
        for w in ('pistol_fullauto', 'smg_fastfire', 'smg_mp40', 'pistol_energy'):
            self.assertNotIn(w, p)

    def test_other_maps_unfiltered(self):
        self.assertIsNone(M.played_walls('harvest_feast'))
        self.assertIsNone(M.played_walls('blackwing'))

    def test_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, 'x.json')
            with open(f, 'w', encoding='utf-8') as fh:
                json.dump({'rows': [{'map': 'mustafar', 'weapon': 'ar_cqb', 'weapon_list_source': 'map_source/zm/x.map'}]}, fh)
            with mock.patch.object(M, 'PLAYED_WALLS', f):
                with self.assertRaises(ValueError):
                    M.played_walls('mustafar')
            with mock.patch.object(M, 'PLAYED_WALLS', os.path.join(d, 'missing.json')):
                with self.assertRaises(OSError):
                    M.played_walls('mustafar')


if __name__ == '__main__':
    unittest.main()
