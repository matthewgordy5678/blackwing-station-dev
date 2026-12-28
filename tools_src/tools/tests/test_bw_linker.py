"""The Blackwing Linker (tools/bw_linker.py): packs from small models made here, read back and compared; wrong input is refused by name; the tools reach it. No other program is started."""
import json, os, shutil, struct, sys, tempfile, unittest
from unittest import mock
import numpy as np
from PIL import Image
TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [TOOLS, os.path.join(TOOLS, 're')]
import bo7_ff_writer as W
import bw_linker as L
try: import custom_ff_core as C, bw_fast_models as FAST
except ImportError: C = None
def setUpModule():
    if C is None: raise unittest.SkipTest("custom_ff_core.py is not in this copy (another maker's file)")
    if not os.path.isfile(L.VALUES_FILE): raise unittest.SkipTest('no material settings on this PC yet: bw_linker.py learn some.ff')
quiet = lambda *a: None


def ball(n, r=10., move=(0, 0, 0)):
    a, b = np.meshgrid(np.linspace(0, np.pi, n), np.linspace(0, 2 * np.pi, n), indexing='ij'); N = np.stack([np.sin(a) * np.cos(b), np.sin(a) * np.sin(b), np.cos(a)], -1).reshape(-1, 3)
    i = np.arange(n * n).reshape(n, n); q = np.stack([i[:-1, :-1], i[1:, :-1], i[1:, 1:], i[:-1, 1:]], -1).reshape(-1, 4); f = np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]])
    P = N * r + move; keep = np.linalg.norm(np.cross(P[f[:, 1]] - P[f[:, 0]], P[f[:, 2]] - P[f[:, 0]]), axis=1) > 1e-6
    return P.astype('f4'), N.astype('f4'), np.stack([b.reshape(-1) / 6.3, a.reshape(-1) / 3.2], 1).astype('f4'), f[keep]


class Linker(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); p = os.path.join(self.d, 'c.png'); Image.fromarray(np.random.default_rng(1).integers(0, 255, (32, 32, 3), np.uint8).repeat(2, 0).repeat(2, 1)).save(p)
        self.rows = [dict(name='t_red', albedo=dict(path=p), normal=dict(path=p, encoding='xy'), roughness=dict(path=p, channel='g')), dict(name='t_glow', albedo=dict(path=p), emissive=dict(path=p))]
        self.side = os.path.join(self.d, 'materials.json'); json.dump(dict(materials=self.rows), open(self.side, 'w'))
    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)
    def model(self, name, *surfs):
        c = os.path.join(self.d, name + '.cast'); C.write_cast(c, name, [(*s, m) for s, m in surfs], {'t_red': {}, 't_glow': {}}); return dict(name=name, cast=c)
    def link(self, *models, **k): return L.link('kmod_t', self.rows, list(models), os.path.join(self.d, 'out'), log=quiet, **k)

    def test_two_models_come_back_as_they_went_in(self):
        a, b = self.model('t_a', (ball(12), 't_red'), (ball(9, 4, (30, 0, 5)), 't_glow')), self.model('t_b', (ball(30, 200), 't_red')); path, rep = self.link(a, b); ff = open(path, 'rb').read()
        self.assertEqual(L.check(ff, 'kmod_t', None, [a, b]), []); self.assertTrue(all(W.verify(ff)[0].values())); self.assertEqual([m['surfaces'] for m in rep['models']], [2, 1])
        self.assertTrue(all(C.check_zone_file(path, 'kmod_t')[1].values()))
    def test_the_check_sees_another_model(self):
        a = self.model('t_a', (ball(12), 't_red')); ff = open(self.link(a)[0], 'rb').read(); self.model('t_a', (ball(12, 10.5), 't_red')); self.assertTrue(any('a point is' in x for x in L.check(ff, 'kmod_t', None, [a])))
    def test_damaged_pack(self):
        a = self.model('t_a', (ball(12), 't_red')); ff = open(self.link(a)[0], 'rb').read()
        for bad in (ff[:-1000], ff[:len(ff) // 2] + bytes([ff[len(ff) // 2] ^ 255]) + ff[len(ff) // 2 + 1:], b'', bytes(500)):
            try: self.assertTrue(L.check(bad, 'kmod_t', None, [a]))
            except (W.BadZone, ValueError, struct.error, IndexError): pass
    def test_same_input_same_pack(self):
        a = self.model('t_a', (ball(12), 't_red')); x = open(self.link(a)[0], 'rb').read(); self.assertEqual(x, open(self.link(a)[0], 'rb').read())
    def test_big_mesh_is_split(self):
        a = self.model('t_big', (ball(100), 't_red')); _p, rep = self.link(a); self.assertGreater(rep['models'][0]['surfaces'], 1)
    def test_refused_by_name(self):
        a = self.model('t_a', (ball(8), 't_red'))
        for change, word in ((dict(name='t_red', albedo=self.rows[0]['albedo'], alpha='blend'), 'see-through'), (dict(name='t_red'), 'no colour picture'), (dict(name='other', albedo=self.rows[0]['albedo']), 'needs materials')):
            with self.assertRaisesRegex(L.LinkError, word): L.link('kmod_t', [change], [a], os.path.join(self.d, 'no'), log=quiet)
            self.assertFalse(os.path.exists(os.path.join(self.d, 'no', 'kmod_t.ff')))
        with self.assertRaisesRegex(L.LinkError, 'twice'): self.link(a, a)
        with self.assertRaisesRegex(L.LinkError, 'no models'): self.link()
    def test_neighbours_stand_together(self):
        P, _N, _uv, f = ball(60); f = f[np.random.default_rng(2).permutation(len(f))]; o = L.near(P, f); self.assertEqual(sorted(map(tuple, o)), sorted(map(tuple, f)))
        size = lambda x: sum(np.ptp(P[x[i:i + 64]].reshape(-1, 3), axis=0).prod() for i in range(0, len(x), 64)); self.assertLess(size(o) * 10, size(f))
    def test_learn(self):
        ff = self.link(self.model('t_a', (ball(8), 't_red')))[0]; to = os.path.join(self.d, 'v.bin'); self.assertEqual(L.learn(ff, to), open(L.VALUES_FILE, 'rb').read()); self.assertEqual(open(to, 'rb').read(), L.learn(ff))
        with mock.patch.object(L, 'VALUES_FILE', os.path.join(self.d, 'none')), self.assertRaisesRegex(L.LinkError, 'learn some.ff'): self.link(self.model('t_b', (ball(8), 't_red')))
        self.rows = self.rows[1:]
        with self.assertRaisesRegex(L.LinkError, 'no plain solid'): L.learn(self.link(self.model('t_c', (ball(8), 't_glow')))[0])
    def test_pieces(self):
        e = np.array([[5, 4], [4, 3], [3, 2], [0, 1], [7, 6]]); self.assertEqual(L._pieces(9, e).tolist(), [0, 0, 2, 2, 2, 2, 6, 6, 8])
    def test_far_picture_places_move_by_whole_tiles(self):
        P, N, uv, f = ball(12); u = L.near_tiles(uv + [40, -7], f); d = u - uv; self.assertTrue(np.allclose(d, np.rint(d), atol=1e-4)); self.assertLess(np.abs(u).max(), 3)

    # ---- the way the tools reach it
    def test_tools_use_it(self):
        a = self.model('t_a', (ball(12), 't_red')); seen = []
        with mock.patch.object(C, '_run_locked', side_effect=AssertionError('no other program')), mock.patch.object(C, '_require_development_allowed', seen.append), mock.patch.object(C, 'MATERIAL_PATCH', C.glow_strength(.5, lambda n: n == 't_glow')):
            for call in (C.linker_build, FAST.linker_build):
                b = os.path.join(self.d, 'b' + call.__module__); ff, _p = call(C.linker_exe('blackwing'), C.linker_profile('blackwing'), 'kmod_t', self.side, [a], b, quiet); self.assertTrue(os.path.isfile(ff)); self.assertTrue(os.path.isfile(os.path.join(b, 'linker.log')))
        self.assertEqual(len(seen), 2)                                # Gaming Mode is asked every time
    def test_gaming_mode_stops_it(self):
        with mock.patch.object(C, '_require_development_allowed', side_effect=RuntimeError('gaming')), self.assertRaisesRegex(RuntimeError, 'gaming'): C.linker_build('blackwing', 'blackwing', 'kmod_t', self.side, [], self.d, quiet)
    def test_animations_say_what_is_missing(self):
        with self.assertRaisesRegex(C.Refused, 'compile-bo7-animation'): C.run_linker('blackwing', 'p05', ['compile-bo7-animation'], self.d, quiet)
    def test_choice(self):
        with mock.patch.dict(os.environ, BW_BO7_LINKER='Blackwing'): self.assertEqual(C.linker_exe(), 'blackwing'); self.assertEqual(C.linker_exe(sys.executable), os.path.abspath(sys.executable))
    def test_whole_mod_folder(self):
        with mock.patch.object(C, 'check_gsc', return_value=None):
            mod = C.build(os.path.join(TOOLS, 'tests', 'test_bundle'), 'bw_t', os.path.join(self.d, 'mods'), linker='blackwing', log=quiet)
        self.assertTrue(C.check_zone_file(os.path.join(mod, 'mod.ff'), 'kmod_bw_t')[0])


if __name__ == '__main__': unittest.main()
