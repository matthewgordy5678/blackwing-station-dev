"""The search for invisible walls. No game, no map.   py -3.12 -B tools/test_blockers.py"""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from map_port import blockers as B
I = np.eye(3)
box = lambda c, h, m=I: (np.array(c, float), m, np.array(h, float), np.abs(m) @ np.array(h, float))
FLOOR = box((100, 0, -10), (400, 400, 10)); P = [((0, 0, 0), [1]), ((192, 0, 0), [0])]


class Ways(unittest.TestCase):
    def go(self, *b, at=(0, 0, 0)):
        return [q[:2] for q in B.blocked(P, [FLOOR, *b], at)]

    def test_open(self): self.assertEqual(self.go(), [])
    def test_wall_across(self): self.assertEqual(self.go(box((96, 0, 60), (4, 200, 60))), [(0, 1)])
    def test_a_thin_one_is_seen(self): self.assertEqual(self.go(box((97, 0, 60), (4, 200, 60))), [(0, 1)])
    def test_he_steps_aside(self): self.assertEqual(self.go(box((96, 0, 60), (10, 10, 60))), [])
    def test_a_step_is_climbed(self): self.assertEqual(self.go(box((96, 0, 10), (20, 200, 10))), [])
    def test_a_beam_over_his_head(self): self.assertEqual(self.go(box((96, 0, 120), (20, 200, 40))), [])
    def test_turned_wall(self):
        c = np.sqrt(.5); self.assertEqual(self.go(box((96, 0, 60), (4, 300, 60), np.array([[c, -c, 0], [c, c, 0], [0, 0, 1]]))), [(0, 1)])
    def test_moved_map(self): self.assertEqual(self.go(box((1096, 500, 60), (4, 200, 60)), at=(1000, 500, 0)), [(0, 1)])


if __name__ == '__main__':
    unittest.main()
