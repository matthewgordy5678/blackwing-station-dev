"""custom_ff_core.linker_build sets the pictures aside during the model steps: made-up project, stand-in linker, no game."""
import hashlib, json, os, sys, tempfile, unittest
from unittest import mock
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import custom_ff_core as C
sha = lambda b: hashlib.sha256(b).hexdigest()


class T(unittest.TestCase):
    def setUp(s):
        s.d = tempfile.mkdtemp(prefix='aside_', dir=os.environ.get('BW_TEST_KEEP')); s.steps = []

    def project(s, where):
        os.makedirs(where); s.pics = {'a1': os.urandom(20000), 'b2': os.urandom(9000), 'c3': os.urandom(100)}; assets = []
        for k, b in s.pics.items():
            with open(os.path.join(where, k), 'wb') as f:
                f.write(b)
            assets.append({'type': 'image', 'id': k, 'data': {'file': k, 'sha256': sha(b)}})
        p = os.path.join(where, 'project.bo7.json')
        with open(p, 'w') as f:
            json.dump({'assets': assets}, f)
        return p

    def pictures(s, p):
        with open(p) as f:
            j = json.load(f)
        out = {}
        for a in j['assets']:
            with open(os.path.join(os.path.dirname(p), a['data']['file']), 'rb') as f:
                out[a['id']] = f.read()
            s.assertEqual(sha(out[a['id']]), a['data']['sha256'])
        return out

    def linker(s, _l, step, args, build, _log, profile=None):
        s.steps.append(step); w = os.path.join(build, step, 'project')
        if step == 'p01_materials':
            return s.project(w)
        if step == 'p04_build':
            with open(os.path.join(build, 'zone_x.ff').replace('zone_x', step + '_') + 'x', 'w'):
                pass
            os.makedirs(os.path.join(build, step))
            with open(os.path.join(build, step, 'kmod_t.ff'), 'wb') as f:
                f.write(b''.join(s.pictures(args[-1]).values()))
            return args[-1]
        if '--project' in args:
            old = args[args.index('--project') + 1]; got = s.pictures(old); os.makedirs(w)
            s.zero[step] = [k for k, b in got.items() if len(b) > 8192 and not any(b[4096:])]
            for k, b in got.items():
                with open(os.path.join(w, k), 'wb') as f:
                    f.write(b)
            with open(old) as f, open(os.path.join(w, 'project.bo7.json'), 'w') as o:
                o.write(f.read())
        return os.path.join(w, 'project.bo7.json')

    def run_it(s, n, aside=True):
        s.zero = {}
        with mock.patch.object(C, 'run_linker', s.linker), mock.patch.object(C, '_require_linker_authorization', lambda *a: None), \
             mock.patch.object(C, 'cast_bones', lambda p: 1), mock.patch.object(C, 'PICTURES_ASIDE', aside), mock.patch.object(C, 'MATERIAL_PATCH', None):
            ff, _p = C.linker_build('l', 'p', 'kmod_t', 'm.json', [{'name': 'm%d' % i, 'cast': 'c'} for i in range(n)], os.path.join(s.d, 'b%d%d' % (n, aside)), lambda *a: None)
        with open(ff, 'rb') as f:
            return f.read()

    def test_zeros_during_the_models_and_the_real_ones_in_the_file(s):
        got = s.run_it(4); s.assertEqual(got, b''.join(s.pics.values()))
        for i in range(1, 5):
            s.assertEqual(s.zero['p02_model_%03d' % i], ['a1', 'b2'])                  # the small one stays
        s.assertEqual(s.zero['p03_register'], [])

    def test_off_and_few_models(s):
        for n, a in ((4, False), (2, True)):
            s.assertEqual(s.run_it(n, a), b''.join(s.pics.values())); s.assertFalse(any(s.zero.values()))

    def test_a_changed_picture_stops_it(s):
        p = s.project(os.path.join(s.d, 'x')); st = os.path.join(s.d, 'st'); real = C.pictures_aside(p, st); s.assertEqual(sorted(real), ['a1', 'b2'])
        with open(os.path.join(st, 'a1.bin'), 'r+b') as f:
            f.write(b'zz')
        with self_raises(s):
            C.pictures_back(p, st, real)


def self_raises(s):
    return s.assertRaises(RuntimeError)


class Names(unittest.TestCase):
    def test_parts_of_a_long_named_map_never_share_a_material(s):
        """Mustafar 12-23: folder names of 32 letters were cut to 30, two room parts got one name, the linker stopped"""
        n = 'zm_mus_mus1_bldg_control010_details'
        a, b = (C.material_name('bw_own_battlefront_mustafar_w_%02d' % i, n) for i in (0, 1)); s.assertNotEqual(a, b); s.assertLessEqual(max(len(a), len(b)), 60)
        s.assertEqual(C.material_name('bw_own_battlefront_outbreak_05', n + 'x' * 9), 'bw_own_battlefront_outbreak_05_' + __import__('hashlib').sha1((n + 'x' * 9).encode()).hexdigest()[:12])   # short ones as before


if __name__ == '__main__':
    unittest.main()
