"""bw_finish_pack: a file of another builder is opened, its gun gets on the name list, the content stays byte for byte. Small made-up BO7 content, no file of the game."""
import os, struct, sys, tempfile, unittest
from unittest import mock
T = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [T, os.path.join(T, 're')]
import bw_finish_pack as F, bw_linker as L
from bw_pack_check import name_hash


def content(names=('bw_test_m',)): return L.assemble([('netconststrings', L.names_record('kmod_x', list(names)))], [])


def other(raw, cut=0, magic=b'IWffc100'):
    "the packing of the other builder: TAFF in the head, no signature block, plain blocks"
    b = bytearray(0xE0); b[:8] = magic; struct.pack_into('<II', b, 8, 0x19, 1); struct.pack_into('<Q', b, 0x38, len(raw)); struct.pack_into('<Q', b, 0x50, 24000)
    b += b'TAFF' + bytes(60) + b'IWC' + struct.pack('<I', len(raw)) + bytes([0, 0, 0, 1])
    for i in range(0, len(raw), 0x10000): p = raw[i:i + 0x10000]; b += struct.pack('<III', len(p), len(p), 0) + p + bytes(-len(p) % 4)
    return bytes(b[:len(b) - cut])


class Finish(unittest.TestCase):
    def test_opens_both_kinds(self):
        raw = content(); self.assertEqual(F.unpack(other(raw), 'none'), raw); self.assertEqual(F.unpack(L.container(raw, 'kmod_x'), 'none'), raw)

    def test_says_what_is_wrong(self):
        for b in (b'PK' + bytes(400), other(content(), cut=30), other(content()).replace(b'IWC', b'IWX')): self.assertRaises(F.Bad, F.unpack, b, 'none')

    def test_name_list(self):
        raw = content(); z, _u = F.walk(raw); new = F.add_names(raw, z, 'kmod_g', ['t10_ar_b_mp', 'pistol_a_mp']); y, _u = F.walk(new)
        self.assertEqual(F.listed(new, y), {'t10_ar_b_mp', 'pistol_a_mp'}); self.assertEqual(len(y.assets), 2); self.assertEqual(new[y.assets[1]['offset']:], raw[z.assets[0]['offset']:]); self.assertEqual(F.listed(raw, z), set())

    def test_reads_the_name_of_a_gun(self):
        g = 'sat_pi_test_mp'; body = struct.pack('<QQ', name_hash(g), F.SET) + b'xx\0' + g.encode() + b'\0'; z = mock.Mock(assets=[dict(type='weapon', name=name_hash(g), offset=0, size=len(body))]); self.assertEqual(F.gun_names(body, z), [g])
        z.assets[0]['name'] ^= 1; self.assertRaises(F.Bad, F.gun_names, body, z)

    def test_makes_a_pack_once(self):
        with tempfile.TemporaryDirectory() as d:
            with open(d + '/a.ff', 'wb') as f: f.write(other(content()))
            o = F.make(d + '/a.ff', d + '/bw_gun_a', ['zm_x'], log=lambda *_: None); self.assertEqual(sorted(os.listdir(o)), ['mod.ff', 'mod.json', 'report.json'])
            with open(o + '/mod.ff', 'rb') as f: self.assertEqual(F.unpack(f.read(), 'none'), content())
            self.assertRaises(F.Bad, F.make, d + '/a.ff', d + '/bw_gun_a'); self.assertRaises(F.Bad, F.make, d + '/a.ff', d + '/Bad Name')


if __name__ == '__main__': unittest.main()
