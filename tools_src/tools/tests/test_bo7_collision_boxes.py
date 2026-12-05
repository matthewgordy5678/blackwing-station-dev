import math, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bo7_collision_boxes as B
STOCK = r'E:\zm_bo7_custom_ff\_newmap\tiles'
HEAD = {'name_hash': 1, 'content_hash_a': 2, 'content_hash_b': 3, 'build_hash': 4, 'mark_30': 0, 'mark_34': 0, 'bodies': [{'surface': 0x158}]}


def stock(n):
    with open(os.path.join(STOCK, n + '.bin'), 'rb') as f:
        return f.read()


class Boxes(unittest.TestCase):
    @unittest.skipUnless(os.path.isdir(STOCK), 'no BO7 tiles on this PC')
    def test_stock_the_same(self):
        for n, count in (('zm_sat_ruby_12', 1), ('zm_sat_ruby_7', 24)):
            b = stock(n)
            v = B.decode(b)
            self.assertEqual((len(v['bodies']), B.encode(v)), (count, b))

    @unittest.skipUnless(os.path.isdir(STOCK), 'no BO7 tiles on this PC')
    def test_says_no(self):
        for n in ('zm_sat_ruby_0', 'zm_sat_hornet_7'):
            with self.assertRaises(B.NotBoxes):
                B.decode(stock(n))

    def down(self, v, x, y, top=400):
        h = B.hit(v, (x, y, top), (x, y, -400))
        return None if h is None else top - h[0] * (top + 400)

    def test_pieces(self):
        for n, want in (('floor', [((4096, 4096), 0), ((4096, 4700), None)]), ('catwalk', [((4096, 3800), 128), ((4096, 3825), None), ((3845, 3800), 128)]), ('stairs', [((3700 + 16 * i, 4096), 8 + 8 * i) for i in range(12)])):
            v = B.decode(B.encode(B.tile(B.PIECES[n], HEAD)))
            for (x, y), z in want:
                g = self.down(v, x, y)
                self.assertEqual(g is None, z is None, (n, x, y, g))
                if z is not None:
                    self.assertAlmostEqual(g, z, 2)

    def test_wall_and_ramp(self):
        v = B.tile(B.PIECES['wall'], HEAD)
        self.assertAlmostEqual(B.hit(v, (4096, 4400, 60), (4096, 4800, 60))[0] * 400, 192, 2)
        self.assertIsNone(B.hit(v, (4096, 4400, 140), (4096, 4800, 140)))
        v = B.tile(B.PIECES['ramp'], HEAD)
        a, b = self.down(v, 4300, 4096), self.down(v, 4500, 4096)
        self.assertAlmostEqual((b - a) / 200, math.tan(math.radians(25)), 3)

    def test_big_tree(self):
        bs = [{'middle': (100 + 200 * i, 100 + 200 * j, 0), 'size': (90, 90, 10 + i + j)} for i in range(20) for j in range(20)]
        v = B.decode(B.encode(B.tile(bs, HEAD)))
        self.assertEqual(sorted(c for n in v['tree'] if n['is_leaf'] for c in n['children'][:n['bodies_below']]), list(range(400)))
        for i in (0, 7, 19):
            self.assertAlmostEqual(self.down(v, 100 + 200 * i, 900), (14 + i) / 2, 2)

    def test_two_tiles(self):
        with self.assertRaises(ValueError):
            B.tile([{'middle': (-9, 0, 0), 'size': (1, 1, 1)}, {'middle': (9, 0, 0), 'size': (1, 1, 1)}], HEAD)


if __name__ == '__main__':
    unittest.main()
