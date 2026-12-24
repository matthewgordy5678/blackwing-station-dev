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
        H = f.slabs(np.array([-250, -250, -50.]), np.array([250, 250, 250.]))
        self.assertAlmostEqual(width(np.zeros((0, 6)), H), width(boxes), delta=4)


if __name__ == "__main__":
    unittest.main()
