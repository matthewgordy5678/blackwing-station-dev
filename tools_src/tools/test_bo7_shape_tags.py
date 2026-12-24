"""bo7_shape_tags: the table is read from a made-up Havok block, and floors get a number that is solid on their own map"""
import os, struct, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bo7_shape_tags as S

G, OK = S.GROUND, S.SOLID


def block(rows, count=None, name=b'ShapeTagData'):
    box = lambda n, d: struct.pack('>I', len(d) + 8) + n + d
    data = bytes(48) + b''.join(struct.pack('<6I', *r) for r in rows) + bytes(24)
    item = struct.pack('<6I', 0, 0, 0, 0x20000000 | S.KIND, 48, len(rows) if count is None else count)
    return bytes(20) + box(b'TAG0', box(b'SDKV', b'20210000') + box(b'DATA', data) + box(b'TYPE', box(b'TST1', name)) + box(b'INDX', box(b'ITEM', item))) + bytes(9)


class T(unittest.TestCase):
    rows = [(0x30000, G, 0xFFFF, 0, 0x980000, 0), (OK, 7, 0xFFFF, 0, 0x980000, 0), (OK, G, 0xFFFF, 0, 0x1580000, 5), (OK, G, 0xFFFF, 0, 0x1580000, 0), (OK, G, 0xFFFF, 0, 0x680000, 0)]

    def test_read(self):
        self.assertEqual(S.read(block(self.rows)), self.rows)

    def test_bad(self):
        for b in (b'nothing', block(self.rows, 9), block(self.rows, name=b'other'), block([(OK, G, 1, 0, 0, 0)])):
            self.assertRaises(ValueError, S.read, b)

    def test_ground(self):
        self.assertEqual(S.ground(self.rows), 3)
        self.assertEqual(S.ground(self.rows + [(OK, G, 0xFFFF, 0, 0x980000, 0)]), 5)      # the flags that held a player come first
        self.assertEqual(S.ground([self.rows[0], (S.STUDIO, G, 0xFFFF, 0, 0, 0)]), 1)
        self.assertRaises(ValueError, S.ground, self.rows[:2])

    def test_for_host(self):
        a = [{'surface': 344, 'x': 1}, {'surface': 0}, {'surface': 1}]
        b, n = S.for_host(a, self.rows)
        self.assertEqual(([q['surface'] for q in b], n), ([3, 3, 1], 2))
        self.assertEqual((b[0]['x'], a[0]['surface']), (1, 344))      # the rest stays, the input too

    @unittest.skipUnless(os.path.isfile('C:/BO7 Kronos/cod25/zm_sat_firefly.ff') and os.environ.get('BW_SLOW_TESTS'), 'set BW_SLOW_TESTS=1 to read the real maps')
    def test_real(self):
        for m, n in (('firefly', 344), ('locust', 181), ('ruby', 459), ('mantis', 256), ('hornet', 145)):
            t = S.table('C:/BO7 Kronos/cod25/zm_sat_%s.ff' % m)
            self.assertEqual((S.ground(t), S.solid(t, 344)), (n, m == 'firefly'))


if __name__ == '__main__':
    unittest.main()
