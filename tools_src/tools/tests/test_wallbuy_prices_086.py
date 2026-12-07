"""G4-REGEN-086: per-map x1 wall-buy prices from data/own_map_wallbuy_prices.json; fail-closed on a missing weapon."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
import bo3_own_map_script as X
import bo3_map_to_bo7 as M


class T(unittest.TestCase):
    def test_own_maps(self):
        self.assertEqual(X.wall_price('zm_prototype', 'sniper_fastbolt'), 5000)
        self.assertEqual(X.wall_price('zm_theater', 'smg_burst'), 700)
        self.assertEqual(X.wall_price('zm_harvest_feast', 't4_ppsh'), 1500)

    def test_no_table_keeps_old(self):
        self.assertEqual(X.wall_price('zm_unknown', 'ar_standard'), 1200)

    def test_fail_closed(self):
        with self.assertRaises(ValueError):
            X.wall_price('zm_factory', 'not_a_gun')
        with self.assertRaises(ValueError):
            M.wall_price('mustafar', 'not_a_gun', 1)

    def test_mustafar(self):
        self.assertEqual(M.wall_price('mustafar', 'ar_famas', 1200), 2000)

    def test_mustafar_export_only_walls(self):
        # G4-MUSTAFAR-220d: the 3 wall-buys in the Mustafar export (Radiant source) that the played ff lacks
        # (MUSTAFAR-WALLBUYS-061). BO3 data: zm_battlefront_outbreak_weapons.csv (Mustafar zone line 278) col 4,
        # lines 21 / 29 / 43. They made bo3_map_to_bo7 stop with "G4: no wall-buy price".
        self.assertEqual(M.wall_price('mustafar', 'pistol_fullauto', 1), 750)
        self.assertEqual(M.wall_price('mustafar', 'smg_fastfire', 1), 1250)
        self.assertEqual(M.wall_price('mustafar', 'smg_mp40', 1), 1500)


if __name__ == '__main__':
    unittest.main()
