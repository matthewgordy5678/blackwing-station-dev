"""The two rules of 12-24: a bevelled kerb is no wall, a doorway is measured on the way that is really walked"""
import types
import unittest

import numpy as np

import bw_port.navmesh as N
from bw_port.solid import bounds_of

FLOOR = [-300, -300, -16, 300, 300, 0]


def body(rows):
    return np.array(rows, float)


def ramp(x0, x1, z0, z1):
    """a body over the whole width whose top climbs from z0 at x0 to z1 at x1"""
    n = np.array([-(z1 - z0), 0, x1 - x0], float)
    n /= np.linalg.norm(n)
    return body([[1, 0, 0, x1], [-1, 0, 0, -x0], [0, 1, 0, 300], [0, -1, 0, 300], [0, 0, 1, z1], [0, 0, -1, 16], [*n, n @ [x0, 0, z0]]])


def width(boxes, hulls=(), clip=(-16, -32, 0, 16, 32, 128)):
    hulls = list(hulls)
    return N.clearance(types.SimpleNamespace(boxes=np.array(boxes, float), hulls=hulls, hb=bounds_of(hulls), agent=N.AGENT), list(clip))


WALLS = [[-16, -300, 0, 16, -32, 128], [-16, 32, 0, 16, 300, 128]]


class Doors(unittest.TestCase):
    def test_plain_door(self):
        self.assertAlmostEqual(width([FLOOR, *WALLS]), 64, delta=4)

    def test_bevelled_kerb_is_no_wall(self):
        up = [[8, -300, 0, 300, 300, 12]]
        self.assertAlmostEqual(width([FLOOR, *WALLS, *up], [ramp(0, 8, 0, 12)]), 64, delta=6)

    def test_high_bevel_stays_a_wall(self):
        up = [[8, -300, 0, 300, 300, 24]]
        self.assertIsNone(width([FLOOR, *WALLS, *up], [ramp(0, 8, 0, 24)]))

    def test_long_steep_slope_stays_a_wall(self):
        up = [[40, -300, 0, 300, 300, 60]]
        self.assertIsNone(width([FLOOR, *up], [ramp(0, 40, 0, 60)]))

    def test_low_rail_through_the_door(self):
        self.assertIsNone(width([FLOOR, *WALLS, [-4, -32, 0, 4, 32, 32]]))

    def test_way_round_a_corner(self):
        """in from the south, out to the west: the north side is a wall"""
        boxes = [FLOOR, [-300, 20, 0, 300, 300, 128], [80, -20, 0, 300, 20, 128], [-300, -300, 0, -80, -20, 128]]
        self.assertAlmostEqual(width(boxes, clip=(-80, -20, 0, 80, 20, 128)), 40, delta=6)

    def test_slit_beside_the_door(self):
        """the two sides also meet in a slit of 3 units: the bent way still counts"""
        boxes = [FLOOR, [-300, 20, 0, 300, 300, 128], [80, -20, 0, 300, 20, 128], [-300, -300, 0, -83, -20, 128], [-300, -300, 0, -80, -200, 128]]
        self.assertAlmostEqual(width(boxes, clip=(-80, -20, 0, 80, 20, 128)), 40, delta=6)

    def test_box_beside_the_door(self):
        self.assertAlmostEqual(width([FLOOR, *WALLS, [-48, -32, 0, -16, 6, 128]]), 26, delta=4)

    def test_faces_measure_like_bodies(self):
        import import_sources as IS
        import mp_to_zm as Z
        if not hasattr(Z, "Fine"):
            self.skipTest("mp_to_zm.py is older than 12-24")
        boxes = [FLOOR, *WALLS, [-48, -32, 0, -16, 6, 128]]
        f = Z.Fine([Z.box_mesh(IS, "x", [(b[:3], b[3:]) for b in boxes])])
        H, hb = f.slabs(np.array([-250, -250, -50.]), np.array([250, 250, 250.]))
        w = N.clearance(types.SimpleNamespace(boxes=np.zeros((0, 6)), hulls=H, hb=hb, agent=N.AGENT), [-16, -32, 0, 16, 32, 128])
        self.assertAlmostEqual(w, width(boxes), delta=4)

    def test_steps_of_the_cells_are_checked(self):
        """tie(): a rail of 30 across the room and a step of 22 cut it, a step of 16 does not"""
        import import_sources as IS
        import mp_to_zm as Z
        if not hasattr(Z, "Fine"):
            self.skipTest("mp_to_zm.py is older than 12-24")
        for more, parts in (([], 1), ([[-4, -300, 0, 4, 300, 30]], 2), ([[1, -300, 0, 300, 300, 22]], 2), ([[1, -300, 0, 300, 300, 16]], 1)):
            m = [Z.box_mesh(IS, "x", [(b[:3], b[3:]) for b in [FLOOR, *more]])]
            g = Z.Grid(m, [], lambda *a: None)
            Z.Fine(m, lambda *a: None).tie(g)
            big = [q for q in g.level_parts(g.strict) if len(q) >= 40]
            self.assertEqual(len(big), parts, more)

    def test_a_new_stair_is_walked_before_it_is_taken(self):
        """leads(): three steps up from the floor are good; with a rail in front of the first one the way stops there"""
        import import_sources as IS
        import mp_to_zm as Z
        if not hasattr(Z, "Fine") or not hasattr(Z.Fine, "leads"):
            self.skipTest("mp_to_zm.py is older than 12-24")
        st = [(-1, 0, 0., False), (0, 0, 16., True), (1, 0, 32., True), (2, 0, 48., True)]
        steps = [Z.cell_box(i, -1, i, 1, h - 16, h) for i, _j, h, _n in st[1:]]
        for more, want in (([], None), ([[-3, -300, 0, 1, 300, 50]], 1)):
            m = [Z.box_mesh(IS, "x", [(b[:3], b[3:]) for b in [FLOOR, *more]])]
            g, f = Z.Grid(m, [], lambda *a: None), Z.Fine(m, lambda *a: None)
            f.tie(g)
            self.assertEqual(f.leads(st, steps), want)


if __name__ == "__main__":
    unittest.main()
