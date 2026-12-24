"""offline tests of mp_joins: small self-made maps, no game file"""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import import_sources as IS
import mp_joins as J
import mp_to_zm as Z

quiet = lambda *a, **k: None                                     # noqa: E731


def slab(name, x0, y0, x1, y1, z, t=16):
    return Z.box_mesh(IS, name, [([x0, y0, z - t], [x1, y1, z])])


def spots(x0, y0, x1, y1, z, step=128):
    return [([x, y, z + 1], 0.0, 'ai') for x in range(x0 + 64, x1, step) for y in range(y0 + 64, y1, step)]


def run(meshes, sp, players, **k):
    g = Z.Grid(meshes, sp, quiet)
    boxes, rep = J.joins(g, sp, players, quiet, **k)
    g2 = Z.Grid(meshes + ([Z.box_mesh(IS, 'bw_ramp', boxes)] if boxes else []), sp, quiet)
    return g, boxes, rep, g2


def main_part(g, sp):
    n = [g.near(s[0], up=64, ok=g.strict) for s in sp]
    return max(sum(q in p for q in n if q is not None) for p in g.level_parts(g.strict))


class Joins(unittest.TestCase):
    def two(self, high, x=1200):
        low, up = (0, 0, 1024, 1024), (x, 0, x + 1024, 1024)
        m = [slab('a', *low, 0), slab('b', *up, high)]
        sp = spots(*low, 0) + spots(*up, high)[:-8]
        ply = [[x + 200, 200, high], [x + 300, 300, high], [x + 500, 500, high], [x + 500, 800, high]]
        return m, sp, ply

    def test_two_decks_become_one(self):
        """a deck 100, 300 and 700 higher, with a gap between them: after the stairs zombies walk to all of it"""
        for high in (100, 300, 700):
            m, sp, ply = self.two(high)
            g, boxes, rep, g2 = run(m, sp, ply)
            self.assertLess(main_part(g, sp), len(sp)); self.assertEqual(len(rep), 1)
            self.assertEqual(main_part(g2, sp), len(sp), high)

    def test_every_step_is_walkable(self):
        m, sp, ply = self.two(700)
        _g, boxes, rep, _g2 = run(m, sp, ply)
        w = rep[0]['way']
        for a, b in zip(w, w[1:]):
            self.assertEqual(abs(a[0] - b[0]) + abs(a[1] - b[1]), 1); self.assertLessEqual(abs(a[2] - b[2]), 18)
        for x, a in enumerate(w):                                # never over or under itself without room for a player
            for b in w[x + 1:]:
                if a[3] and b[3] and a[:2] == b[:2]:
                    self.assertGreaterEqual(abs(a[2] - b[2]), J.HEAD)

    def test_winding_stairs_in_a_shaft(self):
        """decks above each other, a shaft of 8 x 8 cells: only a winding stair fits"""
        S = 1024
        m = [slab('low', 0, 0, S, S, 0)]
        m += [slab('up', *q, 600) for q in ((0, 0, S, 384), (0, 640, S, S), (0, 384, 384, 640), (640, 384, S, 640))]
        m += [Z.box_mesh(IS, 'wall', [([-40, -40, -100], [-8, S + 40, 1200]), ([S + 8, -40, -100], [S + 40, S + 40, 1200]), ([-40, -40, -100], [S + 40, -8, 1200]), ([-40, S + 8, -100], [S + 40, S + 40, 1200])])]
        sp = spots(0, 0, S, S, 0) + spots(0, 0, S, 384, 600)
        g, boxes, rep, g2 = run(m, sp, [[200, 200, 600], [500, 200, 600], [800, 200, 600]])
        self.assertEqual(len(rep), 1); self.assertEqual(main_part(g2, sp), len(sp))

    def test_no_way_through_a_wall(self):
        """the other deck stands in a closed box: nothing is built, nothing is broken"""
        m, sp, ply = self.two(100)
        m += [Z.box_mesh(IS, 'wall', [([1140, -100, -600], [1160, 1130, 1800]), ([2300, -100, -600], [2320, 1130, 1800]), ([1140, -120, -600], [2320, -100, 1800]),
                                      ([1140, 1130, -600], [2320, 1150, 1800]), ([1140, -120, 1800], [2320, 1150, 1820])])]
        _g, boxes, rep, _g2 = run(m, sp, ply)
        self.assertEqual((boxes, rep), ([], []))

    def test_a_roof_gets_no_stairs(self):
        """nothing for players up there: it stays a roof"""
        m, sp, _p = self.two(300)
        _g, boxes, _r, _g2 = run(m, sp, [[200, 200, 0], [400, 400, 0], [600, 600, 0]])
        self.assertEqual(boxes, [])

    def test_player_places(self):
        e = [{'targetname': t, 'origin': '1 2 3'} for t in ('pillage_facility_01', 'locker_area_1', 'compound_hive_03', 'vo_direction_trigger', 'boss_spit_choke_struct', 'delete_on_load', 'alien_spawn_struct')]
        self.assertEqual(len(J.player_spots(e, Z.num3)), 3)


if __name__ == '__main__':
    unittest.main()
