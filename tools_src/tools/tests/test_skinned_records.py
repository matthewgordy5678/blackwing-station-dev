"""custom_ff_core.patch_skinned on small made-up records, and that linker_build asks for a skinned model only when there is a skeleton. No linker, no game."""
import hashlib, json, os, struct, sys, tempfile, unittest
from unittest import mock
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, '..', '..', 'tools'), os.path.dirname(HERE), os.path.join(HERE, 'new')):
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)
import custom_ff_core as C


def mesh(surfs, scale=100.0, total=None):
    """a compiled mesh: header 0x48, one 0xF0 record for each surface, 24 bytes, then the weights"""
    head, rec, data = bytearray(0x48), b'', b''
    struct.pack_into('<H', head, 0x20, len(surfs))
    head[0x24:0x44] = C.bone_mask(set().union(*surfs) if total is None else total)
    for bones in surfs:
        s, w = bytearray(b'\xEE' * 0xF0), b''.join(struct.pack('<HH', b, 65535 // len(bones)) for b in bones)
        struct.pack_into('<f', s, 0x3C, scale); struct.pack_into('<I', s, 0x34, len(w)); struct.pack_into('<I', s, 0x78, len(data))
        rec += s; data += w
    return bytes(head) + rec + bytes(24) + data


def model(name, bones, flags=0x32000004):
    m = bytearray(0xD8) + name.encode() + b'\0' + bytes(32) + bytes([bones]) + bytes(200)
    struct.pack_into('<I', m, 0x1C, flags)
    return bytes(m)


class T(unittest.TestCase):
    def project(s, models):
        s.d = tempfile.mkdtemp(prefix='skin_', dir=os.environ.get('BW_TEST_KEEP')); assets = []
        for i, (name, bones, m) in enumerate(models, 1):
            for typ, b, dep in (('xmodelsurfs', m, []), ('xmodel', model(name, bones), ['xmodelsurfs:%x' % i, 'material:5'])):
                f = '%s_%d.bin' % (typ, i)
                with open(os.path.join(s.d, f), 'wb') as o:
                    o.write(b)
                assets.append({'type': typ, 'id': '%016x' % i, 'dependencies': dep, 'data': {'file': f, 'sha256': hashlib.sha256(b).hexdigest()}})
        p = os.path.join(s.d, 'project.bo7.json')
        with open(p, 'w') as o:
            json.dump({'assets': assets}, o)
        return p

    def read(s, f):
        with open(os.path.join(s.d, f), 'rb') as o:
            return o.read()

    def test_a_body(s):
        p = s.project([('bw_ch_a', 82, mesh([[2, 4, 17], [22], [81, 31, 32]]))]); was = s.read('xmodelsurfs_1.bin')
        s.assertEqual(C.patch_skinned(p), [('bw_ch_a', 3)])
        d, m = s.read('xmodelsurfs_1.bin'), s.read('xmodel_1.bin')
        s.assertEqual(struct.unpack_from('<I', m, 0x1C)[0], 0x32040004); s.assertEqual(len(d), len(was))
        s.assertEqual([d[0x48 + i * 0xF0 + 0xA0:][:12].hex() for i in range(3)], ['0040002800000000' + '00000000', '0002000000000000' + '00000000', '0100000000000080' + '00400000'])
        diff = [i for i in range(len(d)) if d[i] != was[i]]
        s.assertTrue(all(0xA0 <= (i - 0x48) % 0xF0 < 0xC0 for i in diff))                    # nothing else changed
        with open(p) as o:
            for a in json.load(o)['assets']:
                s.assertEqual(a['data']['sha256'], hashlib.sha256(s.read(a['data']['file'])).hexdigest())
        C.patch_skinned(p); s.assertEqual(s.read('xmodelsurfs_1.bin'), d)                    # twice = once

    def test_a_prop_stays_as_it_is(s):
        p = s.project([('bw_prop', 1, mesh([[0]], -1.0))]); was = s.read('xmodel_1.bin'), s.read('xmodelsurfs_1.bin')
        s.assertEqual(C.patch_skinned(p), []); s.assertEqual((s.read('xmodel_1.bin'), s.read('xmodelsurfs_1.bin')), was)

    def test_what_it_refuses(s):
        for m, why in ((mesh([[2, 4]], -1.0), 'skinned-radius'), (mesh([[2, 99]]), 'usable bones'), (mesh([[2, 4]], total={2}), 'does not fit'), (mesh([[2, 4]])[:-4], 'not where')):
            with s.assertRaisesRegex(RuntimeError, why):
                C.patch_skinned(s.project([('bw_ch_a', 82, m)]))

    def test_the_linker_is_asked_for_a_skin(s):
        calls, zone = [], 'kmod_x'

        def run(_l, step, args, build, *_a, **_k):
            calls.append(args); os.makedirs(os.path.join(build, step), exist_ok=True)
            if step == 'p04_build':
                open(os.path.join(build, step, zone + '.ff'), 'w').close()
            return 'project'
        build = tempfile.mkdtemp(prefix='skin_', dir=os.environ.get('BW_TEST_KEEP'))
        with mock.patch.object(C, 'run_linker', run), mock.patch.object(C, '_require_linker_authorization', lambda *_a: None), \
                mock.patch.object(C, 'cast_bones', lambda p: {'body': 82, 'prop': 1}[p]), mock.patch.object(C, 'patch_skinned', lambda _p: calls.append(['PATCH']) or [('body', 1)]) as _m:
            C.linker_build('l', 'p', zone, 's', [{'cast': 'body', 'name': 'a'}, {'cast': 'prop', 'name': 'b'}], build, lambda *_a: None)
            s.assertEqual(['--skinned-radius' in a for a in calls if a[0] == 'compile-bo7-model'], [True, False])
            s.assertEqual([a[0] for a in calls][-3:], ['PATCH', 'register-bo7-models', 'build'])          # build refuses what was changed after the last step
            with mock.patch.object(C, 'patch_skinned', lambda _p: []):
                with s.assertRaisesRegex(RuntimeError, '1 models with a skeleton, 0'):
                    C.linker_build('l', 'p', zone, 's', [{'cast': 'body', 'name': 'a'}], build, lambda *_a: None)

    def test_bones_of_a_cast(s):
        import numpy as np
        p = os.path.join(tempfile.mkdtemp(prefix='skin_', dir=os.environ.get('BW_TEST_KEEP')), 'a.cast')
        v = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], np.float32)
        C.write_cast(p, 'bw_m', [(v, np.tile([0, 0, 1], (3, 1)).astype(np.float32), v[:, :2], np.array([[0, 1, 2]]), 'm')], {'m': {'albedo': 'a.png', 'normal': 'n.png'}})
        s.assertEqual(C.cast_bones(p), 1)


if __name__ == '__main__':
    unittest.main(verbosity=1)
