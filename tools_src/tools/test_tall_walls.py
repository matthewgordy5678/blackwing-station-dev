"""12-24, found by c1bc6beb on Toontown Central: a tall thin wall of two big triangles must be seen at every height, in every cell it crosses"""
import types
import unittest

import mp_to_zm as Z


def wall(w, h, turn=0.0, z=0.0):
    import math
    c, s = math.cos(turn), math.sin(turn)
    p = lambda a, b: (a * c + 7.3, a * s + 7.3, z + b)      # .3: not exactly on the border of a cell
    return types.SimpleNamespace(v=[p(-w, 0), p(w, 0), p(w, h), p(-w, h)], f=[(0, 1, 2), (0, 2, 3)])


class Tall(unittest.TestCase):
    def test_no_window_without_a_point(self):
        for w in (90, 300, 1100):
            for h in (100, 333, 700, 1700):
                for turn in (0, .3, .7854, 1.3):
                    occ = Z.samples([wall(w, h, turn)])[0]
                    whole = [k for k, zs in occ.items() if zs[0] <= 1 and zs[-1] >= h - 1]      # cells the wall crosses from bottom to top
                    self.assertTrue(whole)
                    # crouched place: something must stand between z+40 and z+52
                    bad = [(k, a, b) for k in whole for a, b in zip(occ[k], occ[k][1:]) if b - a > 11]
                    self.assertFalse(bad, (w, h, turn, len(bad), bad[:2]))

    def test_no_place_to_stand_inside(self):
        """floor with the wall on it: no cell in the middle of the wall is a place, crouched or not"""
        for h in range(100, 1800, 37):
            fl = types.SimpleNamespace(v=[(-600, -600, 0), (600, -600, 0), (600, 600, 0), (-600, 600, 0)], f=[(0, 1, 2), (0, 2, 3)])
            occ, up, _ = Z.samples([fl, wall(500, h)])
            only = Z.samples([wall(500, h)])[0]
            self.assertFalse([k for k in only if 0 in Z.levels(up, occ, 40, 52).get(k, ())], h)
