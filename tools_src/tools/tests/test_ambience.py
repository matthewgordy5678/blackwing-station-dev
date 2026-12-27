"""The reader for an original map's placed effects and sounds: text and compiled form must agree, unknown things must stop it. All data here is made up."""
import os
import struct
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bw_port'))
import ambience as A  # noqa: E402

THINGS = [('createLoopSound', [1.5, -2, 3], [270, 0, 0], {'soundalias': 'wind'}),
          ('createOneshotEffect', [10, 20, 30.25], [270, 0, 0], {'fxid': 'fire', 'delay': -15.0, 'soundalias': 'fire_lp'}),
          ('createOneshotEffect', [11, 20, 30.25], [0, 90, 0], {'fxid': 'mist', 'delay': 0.0}),
          ('createIntervalSound', [4, 5, 6], [270, 0, 0], {'delay_min': 5.5, 'delay_max': 13.0, 'soundalias': 'owl'}),
          ('createReactiveEnt', [7, 8, 9], [270, 0, 0], {'soundalias': 'tin', 'reactive_radius': 300.0})]


def text(things, said=None):
    t = 'main()\n{\n\t// CreateFX fx entities placed: %d\n' % (len(things) if said is None else said)
    for k, at, turn, v in things:
        t += '\tent = %s(%s);\n\tent set_origin_and_angles( (%s), (%s) );\n' % (k, ' "%s" ' % v['fxid'] if 'fxid' in v else '', ', '.join(map(str, at)), ', '.join(map(str, turn)))
        t += ''.join('\tent.v[ "%s" ] = %s;\n' % (a, '"%s"' % b if isinstance(b, str) else b) for a, b in v.items()) + '\n'
    return t + '}\n'


def push(v):
    if isinstance(v, str):
        return b'\x53' + struct.pack('<I', 77)
    if v == 0:
        return b'\x78'
    if v == int(v) and 0 < v < 256:
        return b'\x9f' + bytes([int(v)])
    if v == int(v) and -256 < v < 0:
        return b'\x98' + bytes([int(-v)])
    if v == int(v) and 0 < v < 65536:
        return b'\x3f' + struct.pack('<H', int(v))
    return b'\x2b' + struct.pack('<f', v)


def packed(things, kinds=None):
    kinds = kinds or {v: k for k, v in A.KINDS.items()}
    x, code = b'rr\0\0\1\2', b'\x34\x32'
    for k, at, turn, v in things:
        if 'fxid' in v:
            x += v['fxid'].encode() + b'\0'
            code += push('w')
        x += b'\x94\x03' + struct.pack('<H', kinds[k]) + b'\x94\x03<o'
        code += b'\x2d\1\2\3\x56' + struct.pack('<3f', *turn) + b'\x56' + struct.pack('<3f', *at) + b'\x6e\x9d\1\2\3\x69'
        for a, b in v.items():
            x += (b.encode() + b'\0' if isinstance(b, str) else b'') + a.encode() + b'\0'
            code += push(b) + push('key') + bytes(A.TAIL)
    return x, code


def zone(x, code):
    p = zlib.compress(x, 9)
    return b'junk' * 9 + struct.pack('<III', len(p), len(x), len(code)) + b'\xff' * 8 + b'1305\0' + p + code + b'end' * 40


class Ambience(unittest.TestCase):
    def same(self, got):
        self.assertEqual([(k, a, t, v) for k, a, t, v in got], THINGS)

    def test_text(self):
        self.same(A.from_text(text(THINGS)))

    def test_old_comment_is_told_not_believed(self):
        self.assertEqual((len(A.from_text(text(THINGS, 6))), A.said(text(THINGS, 6))), (5, 6))

    def test_a_lost_thing_stops(self):
        with self.assertRaises(ValueError):
            A.from_text(text(THINGS).replace('\tent = createReactiveEnt', '\tother = createReactiveEnt'))

    def test_compiled_is_the_same(self):
        self.same([(A.KINDS[k], a, t, v) for k, a, t, v in A.compiled(*packed(THINGS))])

    def test_unknown_code_stops(self):
        x, code = packed(THINGS[:1])
        with self.assertRaises(ValueError):
            A.compiled(x, code.replace(b'\x69\x53', b'\x69\xee', 1))

    def test_unknown_kind_stops(self):
        with self.assertRaises(ValueError):
            A.sort_out([('number 0x1234', [0, 0, 0], [0, 0, 0], {})])

    def test_sorted(self):
        r = A.sort_out(THINGS, {'fire': 'fx/fire/a'})
        self.assertEqual([len(r[k]) for k in ('effects', 'loops', 'now_and_then', 'answers')], [2, 1, 1, 1])
        self.assertEqual((r['effects'][0]['file'], r['effects'][1]['file'], r['now_and_then'][0]['every']), ('fx/fire/a', None, [5.5, 13.0]))

    def test_whole_file_both_forms(self):
        t = zlib.compress(text(THINGS).encode() + b'\0')
        for z, form in ((b'x' * 50 + b'maps/createfx/m_fx.gsc\0' + t + b'y' * 50, 'text'), (zone(*packed(THINGS)), 'compiled')):
            f = tempfile.NamedTemporaryFile(delete=False)
            f.write(z)
            f.close()
            try:
                r = A.read(f.name, 'm')
            finally:
                os.unlink(f.name)
            self.assertEqual((r['read_from'], r['placed'], r['fog']), (form, 5, None))

    def test_nothing_there_is_an_error(self):
        f = tempfile.NamedTemporaryFile(delete=False)
        f.write(b'nothing' * 20)
        f.close()
        try:
            with self.assertRaises(ValueError):
                A.read(f.name, 'm')
        finally:
            os.unlink(f.name)

    def test_fog_and_sun(self):
        self.assertEqual(A.fogs('ent = maps\\mp\\_art::create_vision_set_fog( "a" );\n\tent.red   = 0.2;\n\tent.sunDir   = (1, 2, -3);\n\tent.x = [ "q" ];\n'), {'a': {'red': .2, 'sunDir': [1, 2, -3]}})
        self.assertEqual(A.settings('r_a    "1"\nr_b "x y"\n'), {'r_a': '1', 'r_b': 'x y'})


if __name__ == '__main__':
    unittest.main()
