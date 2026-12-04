"""newmap_gate.py: an honest writer passes, copied bytes and a forgetful writer do not"""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import newmap_gate as G

DATA = bytes(range(7, 207))
CODE = dict(
    good="import struct\ndef decode(b): return {'values': list(struct.unpack('<%df' % (len(b)//4), b))}\ndef encode(d): return struct.pack('<%df' % len(d['values']), *d['values'])\n",
    copy="def decode(b): return {'stuff': b.hex()}\ndef encode(d): return bytes.fromhex(d['stuff'])\n",
    blist="def decode(b): return {'stuff': list(b)}\ndef encode(d): return bytes(d['stuff'])\n",
    words="import struct#def decode(b): return {'s': [{'kind': 'block', 'words': {'u32': list(struct.unpack('<%dI' % (len(b)//4), b))}}]}#def encode(d): return struct.pack('<50I', *d['s'][0]['words']['u32'])#".replace('#', chr(10)),
    floats="import struct#def decode(b): return {'points': list(struct.unpack('<%dI' % (len(b)//4), b))}#def encode(d): return struct.pack('<50I', *d['points'])#".replace('#', chr(10)),
    keep="K = [b'']\ndef decode(b):\n K[0] = b\n return {}\ndef encode(d): return K[0]\n")


class Gate(unittest.TestCase):
    def test_all(self):
        with tempfile.TemporaryDirectory() as d:
            sys.path.insert(0, d)
            self.addCleanup(sys.path.remove, d)
            r = {}
            for n, c in CODE.items():
                with open(os.path.join(d, 'gx_%s.py' % n), 'w') as f:
                    f.write(c)
                r[n] = G.check('x', DATA, 'gx_' + n)
        assert r['good'][0] and r['good'][1] == 0
        assert r['copy'][0] and r['copy'][1] > .9
        assert r['blist'][0] and r['blist'][1] > .9
        for n in ('words', 'floats'):
            assert r[n][0] and r[n][1] > .9, (n, r[n])
        assert not r['keep'][0]


if __name__ == '__main__':
    unittest.main()
