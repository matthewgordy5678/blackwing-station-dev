"""Own made-up data only: no game files, no GrayWolf tables needed."""
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import bo7_map_inspect as m  # noqa: E402

TABLES = {'demo': ['SELF|24', 'IF|u64@8 != 0', 'IF|(u64@8 >> 63) != 0', 'MARK|a', 'READ|8', 'ENDIF', 'IF|(u64@8 & 1152921504606846976) != 0',
                   'ARRAY|u32@16|4|four', 'ENDIF', 'ENDIF', 'STR+'], 'four': []}
TYPES = {m.fnv32('demo'): 'demo'}


def zone(extra=b''):
    body = struct.pack('<QQII', 0x1234, 1 << 60, 3, 0) + struct.pack('<3I', 1, 2, 3) + b'hello\0'
    strings = struct.pack('<2Q', 1 << 61, 0) + b'one\0'
    assets = struct.pack('<I4xQ', m.fnv32('demo'), m.HERE) + struct.pack('<I4xQ', m.fnv32('demo'), 0x55)
    head = bytearray(0x30)
    struct.pack_into('<I', head, 0, 2)
    struct.pack_into('<I', head, 0x24, 1)
    return bytes(head) + strings + assets[:16] + body + extra


class T(unittest.TestCase):
    def test_hash(self):
        self.assertEqual(m.fnv32('xmodel'), 0xDDC67364)         # seen in real zones
        self.assertEqual(m.fnv32('particlesystem'), 0xB10E2D1E)

    def test_walk_is_exact(self):
        z = m.Zone(zone(), (TABLES, TYPES))
        self.assertEqual([(a['type'], a['size'], a['name']) for a in z.assets], [('demo', 24 + 12 + 6, 0x1234)])
        self.assertEqual([p[0] for p in z.parts(z.assets[0])], ['array', 'text'])
        self.assertEqual(z.summary(), {'demo': (1, 42)})

    def test_wrong_data_is_refused(self):
        for bad in (zone(b'x'), zone()[:-3], b'', b'\xff' * 100):
            with self.assertRaises(m.ZoneError):
                m.Zone(bad, (TABLES, TYPES))

    def test_table_code_is_checked(self):
        with self.assertRaises(m.ZoneError):
            m._expr('__import__("os")')

    def test_entities(self):
        cls, org = 0x85D9EDA284F364CD, 0x78ED774AFE1CC998
        text = b'worldspawn\0info_player_start\0'
        tok = [5 << 29, 0, 5 << 29 | 1, 11, 2 << 29 | 1 << 21]
        b = struct.pack('<5I', len(tok), 2, 0, 1, len(text)).ljust(0x60, b'\0') + struct.pack('<5I2Q3f', *tok, cls, org, 1, 2, 3.5) + text
        self.assertEqual(m.decode_entities(b, 0), [{'classname': 'worldspawn'}, {'classname': 'info_player_start', 'origin': [1, 2, 3.5]}])
        with self.assertRaises(m.ZoneError):
            m.decode_entities(b[:-1], 0)

    def test_emptiest_spot(self):
        d, x, y = m.emptiest([-100, -100, 0, 100, 100, 10], [{'box': [-100, -100, 0, 0, 100, 5]}, {'box': [-9e5, -9e5, 0, 9e5, 9e5, 5]}])
        self.assertEqual((round(d), round(x)), (95, 95))

    def test_nav_checksum(self):
        self.assertEqual(m.nav_checksum(b'\0' * 24 + struct.pack('<3I', 0xFFFFFFFF, 2, 5)), 6)


if __name__ == '__main__':
    unittest.main()
