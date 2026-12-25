"""tests of walknet.py, netpack.py and script_walk.py on small made-up places; needs no game file except Oodle for the pack tests (py -3.15)"""
import os
import sys
import tempfile
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import script_walk as SW  # noqa: E402
import walknet as K  # noqa: E402

PLATE = [-200, -200, -10, 200, 200, 0]


def net(flat, points, links, radius=15.0, turned=(), rounds=1):
    P = K.along(points, links)
    earth, ways = K.ground(flat, list(turned), P, 2.0), []
    for _ in range(rounds + 1):
        n = K.net_of(earth, P, radius, 72.0, 18.0, [(points[i], points[j]) for i, j in ways], log=lambda *a: None)
        X = np.asarray(n.corners, np.float32)
        w = K.Walk([X[p] for p in n.polys])
        ways += [q for q in K.torn(w, points, links) if q not in ways]
    return n, w


class Net(unittest.TestCase):
    A, B, L = (-150.0, 0.0, 0.0), (150.0, 0.0, 0.0), [[1], [0]]

    def joined(self, flat, **k):
        n, w = net(flat, [self.A, self.B], self.L, **k)
        return w.at(self.B)[0] in w.flood(w.at(self.A)[0]), n

    def test_open_floor(self):
        self.assertTrue(self.joined([PLATE])[0])

    def test_a_wall_stays_a_wall(self):
        ok, n = self.joined([PLATE, [-5, -200, 0, 5, 200, 120]])
        self.assertFalse(ok)
        self.assertEqual(len(n.leaps), 1)

    def test_a_shut_window_stays_shut(self):
        """a sill of 40 with an opening over it: walk 3 brings zombies through windows, the net must not"""
        self.assertFalse(self.joined([PLATE, [-5, -200, 0, 5, 200, 40], [-5, -200, 110, 5, 200, 200]])[0])

    def test_joint_between_two_plates(self):
        self.assertTrue(self.joined([[-200, -200, -10, -4, 200, 0], [4, -200, -10, 200, 200, 0]])[0])

    def test_a_ditch_is_no_floor(self):
        self.assertFalse(self.joined([[-200, -200, -10, -40, 200, 0], [40, -200, -10, 200, 200, 0]])[0])

    def test_narrow_way_somebody_walks(self):
        """24 wide: the rule for a body of 30 leaves it out, the walk points say that it is a way"""
        walls = [[-60, -200, 0, 60, -12, 120], [-60, 12, 0, 60, 200, 120]]
        self.assertFalse(self.joined([PLATE] + walls, rounds=0)[0])
        self.assertTrue(self.joined([PLATE] + walls)[0])

    def test_one_step_too_high(self):
        """21 instead of 18, as on the stairs of Nacht; 40 stays a wall"""
        for high, want in ((21, True), (40, False)):
            n, w = net([[-200, -200, -10, 0, 200, 0], [0, -200, -10, 200, 200, high]], [self.A, (150.0, 0.0, float(high))], self.L)
            self.assertEqual(w.at((150, 0, high))[0] in w.flood(w.at(self.A)[0]), want, high)

    def test_post_in_the_middle_of_a_way(self):
        self.assertTrue(self.joined([PLATE, [-12, -8, 0, 12, 8, 300]])[0])


SCRIPT = "bw_a()\n{\n    bw_m_walk();\n    bw_kib_build();\n}\n" + SW.HOOKS[1][0] + SW.HOOKS[2][0] + SW.HOOKS[3][0] + SW.HOOKS[4][0] + SW.PLACE


class Script(unittest.TestCase):
    def test_goes_in_once(self):
        new, why = SW.change(SCRIPT)
        self.assertIsNone(why)
        self.assertTrue(SW.has(new))
        self.assertEqual(SW.change(new), (new, None))
        for q in ("bw_nw_init();", "bw_nw_door();", "self thread bw_nw_run();", "bw_nw_free()"):
            self.assertIn(q, new)

    def test_line_ends_stay(self):
        new, why = SW.change(SCRIPT.replace("\n", "\r\n"))
        self.assertIsNone(why)
        self.assertEqual(new.count("\n"), new.count("\r\n"))

    def test_another_script_stays_as_it_is(self):
        for t in (SCRIPT.replace("bw_m_walk();", "bw_m_walks();"), SCRIPT + SW.HOOKS[0][0], SCRIPT + "level.bw_nw_x = 1;"):
            new, why = SW.change(t)
            self.assertEqual(new, t)
            self.assertTrue(why)

    def test_no_written_zero_and_brackets(self):
        """Kronos reads a written 0 as undefined"""
        from map_port import gsc
        self.assertEqual(gsc.no_zero(SW.CODE)[1], [])
        self.assertEqual(SW.CODE.count("{"), SW.CODE.count("}"))


class Pack(unittest.TestCase):
    def test_both_ways(self):
        try:
            import netpack as N
        except ImportError as e:
            self.skipTest(str(e))
        import bo7_nav_write as W
        src = os.environ.get("BW_FLOOR_PACK")
        if not src:
            self.skipTest("BW_FLOOR_PACK (a floor pack folder with one square) is not set")
        blob = W.asset({0: [np.array([[0, 0, 0], [0, 50, 0], [50, 50, 0], [50, 0, 0]], np.float32)]}, "kmod_test_nav")
        d = tempfile.mkdtemp(prefix="bw_net_")
        r = N.make(src, blob, d + "/a")
        self.assertEqual(r["parts"], 2)
        r = N.make(src, blob, d + "/b", "bw_net_test", ["zm_bw_test"])
        self.assertEqual((r["parts"], r["zone"]), (1, "kmod_bw_net_test"))
        self.assertRaises(N.NetPackError, N.make, d + "/a", blob, d + "/c")
        self.assertRaises(N.NetPackError, N.make, src, blob, d + "/b")


if __name__ == "__main__":
    unittest.main()
