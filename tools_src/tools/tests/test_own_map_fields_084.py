"""RECIPE-FIELDS-084: fields only (no overlays) shrink the diff; unknown key / bad anchor fail closed."""
import os, sys, unittest
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import own_map_fields as F

T = 'bw_m0_set()\n{\n    level.bw_m_start = (1, 2, 3);\n}\n\nbw_m0_build()\n{\n    bw_kib_mach2("m", 1, 2, 3, 0, "nperk", 2000, "specialty_phd_flopper", "PhD Flopper");\n    bw_m_prop("x_zod_bubblegum_machine_with_lion", (5, level.bw_kia_z - 6, 7), (0, 0, 0));\n}\n'


class T1(unittest.TestCase):
    def test_fields(self):
        t = F.apply(T, 0, {'starts': [[0, -5, 2]], 'start_yaw': 90, 'machines_from_props': True,
                           'perk_swaps': {'specialty_phd_flopper': {'specialty': 'specialty_z_mod', 'name': 'Mule Kick'}}})
        self.assertIn('level.bw_m_starts[level.bw_m_starts.size] = (level.bw_kia_z, level.bw_kia_z - 5, 2);', t)
        self.assertIn('level.bw_m_syaw = 90;', t)
        self.assertIn('bw_kib_machine("gum", 5, level.bw_kia_z - 6, 7, "GobbleGum");', t)
        self.assertIn('"specialty_z_mod", "Mule Kick");', t)

    def test_unknown_key(self):
        with self.assertRaises(F.FieldError):
            F.apply(T, 0, {'nope': 1})

    def test_missing_anchor(self):
        with self.assertRaises(F.FieldError):
            F.apply(T, 0, {'door_cells': {'no_door': '1'}})

    def test_a_cut_name_sells_too(self):
        """63 letters are all BO7 takes: the Station's and Mustafar's gum machines lost the end of their name and sold nothing"""
        gum = F.GUM[:-1]
        for m in ('bw_own_battlefront_mustafar_w_things_zod_bubblegum_machine_with', 'bw_own_battlefront_outbreak_things_zod_bubblegum_machine_with_l',
                  'bw_own_battlefront_outbreak_things_zod_bubblegum_machine_with_2', 'bw_own_x_things' + gum):
            self.assertEqual(F._sells(m), gum, m)
            self.assertIn('bw_kib_machine("gum", 5,', F.apply(T.replace('x_zod_bubblegum_machine_with_lion', m), 0, {'machines_from_props': True}))
        for m in ('bw_own_x_things_zod_bubblegum_sign', 'bw_own_battlefront_outbreak_things_zod_bubblegum_machine_globe'):
            self.assertIsNone(F._sells(m), m)


class Switch(unittest.TestCase):
    def test_the_floor_of_a_switch_on_a_wall(self):
        import bo3_own_map as M

        class Room:
            """floors [(x, y, z)]; the same rule as Solid.floor"""
            def __init__(self, *f): self.f = f
            def floor(self, x, y, z, reach=3, up=90):
                q = [((a // 32 - x // 32) ** 2 + (b // 32 - y // 32) ** 2 + abs(h - z) / 16, h) for a, b, h in self.f
                     if abs(a // 32 - x // 32) <= reach and abs(b // 32 - y // 32) <= reach and abs(h - z) < up]
                return min(q)[1] if q else None
        at = (490.0, 2674.0, 144.0)
        self.assertEqual(M.switch_floor(Room((490, 2674, 160), (490, 2706, 96)), at), 96)     # not the ledge above it
        self.assertEqual(M.switch_floor(Room((490, 2674, 144)), at), 144)                     # one that stands on the floor
        self.assertEqual(M.switch_floor(Room((490, 2866, 0)), at), 0)                         # high and far from the floor
        self.assertIsNone(M.switch_floor(Room((490, 5000, 96)), at))


if __name__ == '__main__':
    unittest.main()
