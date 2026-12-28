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
        for change, word in ((dict(name='t_red', albedo=self.rows[0]['albedo'], alpha='blend'), 'see-through|link_exact'), (dict(name='t_red'), 'no colour picture'), (dict(name='other', albedo=self.rows[0]['albedo']), 'needs materials')):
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
    # ---- moves, real metal, holes
    def move(self, name, *curves, rate=30., loop=0, notes=()):
        n = [9000]
        def nd(i, props, kids=()): n[0] += 1; return C._node(struct.unpack('<I', i)[0], n[0], [C._prop(*p) for p in props], list(kids))
        k = [nd(b'curv', [('nn', 's', b), ('kp', 's', kp), ('kb', 'h', np.asarray(kb, 'u2')), ('kv', 'v4' if kp == 'rq' else 'f', np.asarray(kv, 'f4')), ('m', 's', m)]) for b, kp, kb, kv, m in curves] + [nd(b'notf', [('n', 's', x), ('kb', 'h', np.asarray(f, 'u2'))]) for x, f in notes]
        p = os.path.join(self.d, name + '.cast'); open(p, 'wb').write(struct.pack('<IIII', 0x74736163, 1, 1, 0) + nd(b'root', [], [nd(b'anim', [('fr', 'f', [rate]), ('lo', 'b', [loop])], k)])); return p
    turn = staticmethod(lambda a: np.stack([0 * np.asarray(a), 0 * np.asarray(a), np.sin(np.asarray(a) / 2), np.cos(np.asarray(a) / 2)], 1))
    def test_move_at_every_frame(self):
        S = [('tag_origin', -1, np.zeros(3), np.array([0, 0, 0, 1.])), ('j_a', 0, np.array([5., 0, 0]), self.turn([.5])[0]), ('j_b', 1, np.array([0, 2., 0]), np.array([0, 0, 0, 1.])), ('j_c', 1, np.zeros(3), np.array([0, 0, 0, 1.]))]
        m = self.move('m', ('j_a', 'rq', range(20), self.turn(np.arange(20) * .1), 'absolute'), ('j_a', 'tx', [0, 9, 19], [5, 9, 5], 'absolute'), ('j_a', 'tz', [0, 4], [0, 1], 'absolute'), ('j_b', 'rq', [0, 7, 19], self.turn([0, 1, 2]), 'relative'), ('j_b', 'ty', [0], [3], 'relative'), ('j_c', 'rq', [0], self.turn([.4]), 'absolute'), ('nobody', 'tx', [0], [1], 'absolute'), rate=24., loop=1, notes=[('fire', [3])])
        d, info = L.move_record('t_m', L.read_move(m), S, .5); self.assertEqual((info['frames'], info['bones'], info['excludedBones'], info['looping'], info['notes']), (20, 3, ['nobody'], True, ['fire'])); self.assertEqual(L._check_move(dict(name='t_m', cast=m), d, S, .5), [])
        still = self.move('s', ('j_c', 'rq', [0], self.turn([.4]), 'absolute')); q, _i = L.move_record('s', L.read_move(still), S); self.assertEqual(L._read_moves(q)[0]['freq'], 0); self.assertEqual(L._check_move(dict(name='s', cast=still), q, S, 1.), [])          # one picture: no speed, as the old linker writes it
        got = L._read_moves(d)[1]; b = got[L.bone_id('j_b')]; self.assertTrue(np.allclose(b[3], [[0, 1.5, 0]])); self.assertTrue(np.allclose(got[L.bone_id('j_a')][3].max(0), [2, 0, .5], atol=1e-3))
        self.assertTrue(L._check_move(dict(name='t_m', cast=self.move('n', ('j_a', 'rq', range(20), self.turn(np.arange(20) * .11), 'absolute'))), d, S, .5))
    def test_moves_that_are_refused(self):
        S = [('tag_origin', -1, np.zeros(3), np.array([0, 0, 0, 1.]))]; ok = ('tag_origin', 'tx', [0, 5], [0, 1], 'absolute')
        for word, c in (('bigger|changes', ('tag_origin', 'sx', [0, 5], [1, 2], 'absolute')), ('kind', (*ok[:4], 'additive')), ('no bone', ('other', *ok[1:]))):
            with self.assertRaisesRegex(L.LinkError, word): L.move_record('x', L.read_move(self.move('r', c)), S)
    def test_settings_in_a_program_file(self):
        import bw_paths; w = os.path.join(self.d, 'w', 'tools'); os.makedirs(w); shutil.copy(L.VALUES_FILE, w)
        with mock.patch.object(L, 'VALUES_FILE', self.d + '/none'), mock.patch.object(bw_paths, 'workbench', return_value=self.d + '/w'):
            with self.assertRaisesRegex(L.LinkError, 'learn'): L._values()
            with mock.patch.object(sys, 'frozen', True, create=True): self.assertEqual(len(L._values()), 504)
    def test_painted_points_are_told(self):
        a = self.model('t_a', (ball(8), 't_red')); t = L.read_cast_tree
        def tree(path, e):
            x = t(path, e)
            for k in x['kids'][0]['kids']:
                if k['id'] == L.CAST['mesh']: k['props'].pop('n', None); k['props']['c0'] = np.arange(len(np.asarray(k['props']['vp']).reshape(-1, 3)), dtype='u4')
            return x
        with mock.patch.object(L, 'read_cast_tree', tree): m = L.read_model(a['cast']); self.assertEqual(m['meshes'][0]['name'], 'mesh_0'); _p, rep = self.link(a)
        self.assertEqual(rep['models'][0]['colours_left_out'], ['mesh_0']); self.assertNotIn('colours_left_out', self.link(a)[1]['models'][0])
    def test_command_line_stops_politely(self):
        import bw_build_guard as G, bo7_map_inspect as I, io, contextlib; a = self.model('t_a', (ball(8), 't_red')); line = ['link', '--name', 'kmod_t', '--materials', self.side, '--model', 't_a=' + a['cast'], '--out', self.d + '/cli']
        for what in (mock.patch.object(G, 'state', return_value=dict(active=True)), mock.patch.object(I, 'Zone', side_effect=I.ZoneError('no tables'))):
            q = io.StringIO()
            with what, contextlib.redirect_stdout(q): self.assertEqual(L.main(line), 1)
            self.assertRegex(q.getvalue(), 'NOT MADE: (Gaming Mode|no tables.*BO7_ZONE_TABLES)'); self.assertFalse(os.path.exists(self.d + '/cli/kmod_t.ff'))
    def test_long_move_keeps_its_time(self):
        S = [('tag_origin', -1, np.zeros(3), np.array([0, 0, 0, 1.])), ('j_a', 0, np.zeros(3), np.array([0, 0, 0, 1.]))]; a = np.arange(701) * .01; q = self.turn(a); q[::2] *= -1          # the same turns, signs up and down
        m = self.move('l', ('j_a', 'rq', range(701), q, 'absolute'), ('j_a', 'tx', [0, 350, 700], [0, 7, 0], 'absolute'), ('tag_origin', 'tx', [0], [4], 'absolute'), notes=[('fire', [350])]); d, info = L.move_record('l', L.read_move(m), S)
        self.assertEqual((info['frames'], info['source_frames'], info['notes']), (256, 701, ['fire'])); h, got = L._read_moves(d); self.assertAlmostEqual(1 / h['freq'], 700 / 30, 3); f, r, sf, sh = got[L.bone_id('j_a')]
        r = r / np.linalg.norm(r, axis=1)[:, None]; self.assertLess(1 - np.abs((r * self.turn(f * 700 / 255 * .01)).sum(1)).min(), 1e-6); self.assertAlmostEqual(sh[:, 0].max(), 7, delta=.03); self.assertEqual((f[-1], sf[-1]), (255, 255)); self.assertEqual(L._check_move(dict(name='l', cast=m), d, S, 1.), [])
    def test_pack_with_moves(self):
        a = self.model('t_a', (ball(8), 't_red')); mv = [dict(name=n, model='t_a', cast=self.move(n, ('tag_origin', 'tx', [0, 9], [0, k], 'absolute'))) for k, n in ((1, 't_z'), (2, 't_b'))]; path, rep = self.link(a, moves=mv); ff = open(path, 'rb').read()
        self.assertEqual(L.check(ff, 'kmod_t', None, [a], mv), []); self.assertTrue(L.check(ff, 'kmod_t', None, [a], mv[:1])); self.assertEqual([m['name'] for m in rep['moves']], ['t_z', 't_b'])
        with self.assertRaisesRegex(L.LinkError, 'not in this pack'): self.link(a, moves=[dict(mv[0], model='who')])
    def test_real_metal_and_holes(self):
        p = os.path.join(self.d, 'leaf.png'); q = np.full((64, 64, 4), 200, 'u1'); q[:32, :, 3] = 0; Image.fromarray(q).save(p); g = os.path.join(self.d, 'steel.png'); Image.fromarray(np.full((64, 64, 3), 255, 'u1')).save(g)
        rows = [dict(self.rows[0], metal=dict(path=g)), dict(name='t_glow', albedo=dict(path=p), alpha='cut')]; json.dump(dict(materials=rows), open(self.side, 'w')); a = self.model('t_a', (ball(12), 't_red'), (ball(9), 't_glow'))
        with mock.patch.object(C, '_require_development_allowed'), mock.patch.dict(os.environ, BW_AS_IS_HOLES='off'): ff, rep = C.linker_build('blackwing', 'blackwing', 'kmod_t', self.side, [a], os.path.join(self.d, 'x'), quiet); self.assertEqual(os.environ['BW_AS_IS_HOLES'], 'off')
        self.assertEqual(json.load(open(rep))['see_through'], ['cut']); import bo7_map_inspect as I, bw_as_is as A; b = open(ff, 'rb').read(); raw = W.raw_of(b, W.parse(b)); M = {x['name'] & ~L.TOP: A.Record(raw[x['offset']:x['offset'] + x['size']]) for x in I.Zone(raw).of('material')}
        self.assertTrue(M[L.asset_id('t_glow')].const[0x5a][1] & 4); self.assertFalse(M[L.asset_id('t_red')].const[0x5a][1] & 4); self.assertEqual(M[L.asset_id('t_red')].const[0x5d][7], 255)          # hole switch; mean metal
    def test_one_model_test_pack(self):
        import bw_test_pack as T; a = self.model('t_a', (ball(12), 't_red')); pic = self.rows[0]['albedo']['path']; C.write_cast(a['cast'], 't_a', [(*ball(12), 't_red')], {'t_red': dict(albedo=pic, normal=pic)}); mv = self.move('go', ('tag_origin', 'tx', [0, 9], [0, 3], 'absolute')); out = os.path.join(self.d, 'o'); k = os.path.join(self.d, 'cod25', 'kronos'); os.makedirs(k + '/mods/other'); json.dump(dict(enabled=dict(other=True)), open(k + '/mods.json', 'w'))
        with mock.patch.object(C, 'check_gsc', return_value=True), mock.patch.object(C, '_require_development_allowed'), mock.patch.object(C, 'kronos_mods', return_value=k + '/mods'), mock.patch.object(C, 'backups_dir', return_value=self.d + '/bak'), mock.patch.object(T, '_closed'):
            mod = T.make(a['cast'], out, [mv], exact=False, log=quiet); s = open(os.path.join(mod, 'scripts', os.listdir(mod + '/scripts')[0])).read(); self.assertIn('scriptmodelplayanim( "bw_test_go" )', s); self.assertEqual(s.count('{'), s.count('}'))
            with mock.patch.object(T, '_left_out', return_value=[]): T.put_in(mod, log=quiet); self.assertEqual(json.load(open(k + '/mods.json'))['enabled'], dict(other=True, bw_model_test=True)); T.put_in(mod, log=quiet); T.take_out(log=quiet)
            self.assertEqual((json.load(open(k + '/mods.json'))['enabled'], os.listdir(k + '/mods')), (dict(other=True), ['other']))
            with mock.patch.object(T, '_left_out', side_effect=[[], ['x']]), self.assertRaisesRegex(C.Refused, 'no room'): T.put_in(mod, log=quiet)
            self.assertEqual(os.listdir(k + '/mods'), ['other'])
        with self.assertRaisesRegex(C.BadInput, 'is not there'): C.write_cast(a['cast'], 't_a', [(*ball(8), 't_red')], {'t_red': dict(albedo='gone.png')}); T.rows_of(a['cast'])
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
        with self.assertRaisesRegex(C.Refused, 'together with the model'): C.run_linker('blackwing', 'p05', ['compile-bo7-animation'], self.d, quiet)
    def test_choice(self):
        with mock.patch.dict(os.environ, BW_BO7_LINKER='Blackwing'): self.assertEqual(C.linker_exe(), 'blackwing'); self.assertEqual(C.linker_exe(sys.executable), os.path.abspath(sys.executable))
    def test_whole_mod_folder(self):
        with mock.patch.object(C, 'check_gsc', return_value=None):
            mod = C.build(os.path.join(TOOLS, 'tests', 'test_bundle'), 'bw_t', os.path.join(self.d, 'mods'), linker='blackwing', log=quiet)
        self.assertTrue(C.check_zone_file(os.path.join(mod, 'mod.ff'), 'kmod_bw_t')[0])


if __name__ == '__main__': unittest.main()
