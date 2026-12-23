"""Look of a Map Maker map, gun packs, all maps. No game, no linker, no GrayWolf, no Blender."""
import json, os, re, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bo3_all_maps as A
import bo3_weapon_pack as P
import map_look_gui as G
import map_look_to_ff as L

ROOM = {'id': 'a', 'name': 'Hall', 'bounds': {'x0': 0, 'y0': 0, 'x1': 512, 'y1': 400, 'floor_z': 0, 'ceiling_z': 200}}
PROJ = {'map': 'imp_t', 'bo7map': 'zm_sat_hornet', 'anchor_bo3': [0, 0, 0], 'anchor_bo7': [0, 0, 0], 'rooms': [ROOM],
        'walls': [{'room': 'a', 'center': [256, -4, 100], 'half': [256, 4, 100], 'floor_side': [1, 1]},
                  {'room': 'a', 'center': [516, 200, 100], 'half': [4, 50, 100], 'purpose': 'door', 'targetname': 'd1'}]}


class Look(unittest.TestCase):
    def test_room_faces_look_inside(self):
        m = L.room_mesh(PROJ, ROOM)
        P_, N, _u, F = (np.concatenate(x) if i < 3 else x for i, x in enumerate(m.p['floor']))
        self.assertTrue((N == (0, 0, 1)).all())
        self.assertEqual([P_[:, 0].min(), P_[:, 0].max(), P_[:, 1].max()], [0, 512, 400])
        self.assertTrue((np.concatenate(m.p['ceiling'][1])[:, 2] < 0).all())
        f = np.array(F).reshape(-1, 3)
        n = np.cross(P_[f[:, 1]] - P_[f[:, 0]], P_[f[:, 2]] - P_[f[:, 0]])
        area = np.linalg.norm(n, axis=1).sum() / 2
        self.assertAlmostEqual(area, 512 * 400, delta=1)

    def test_yard_has_no_ceiling(self):
        self.assertNotIn('ceiling', L.room_mesh(PROJ, dict(ROOM, name='Courtyard')).p)
        self.assertNotIn('ceiling', L.room_mesh(PROJ, ROOM, sky=['a']).p)

    def test_moves_adds_the_fit(self):
        p = dict(PROJ, **{'import': {'levels': [{'offset': [10, 0, 5]}, {}], 'level_fit': {'levels': [[0, 1, 1, 1, 'moved -4 2.5 0'], [1, 1, 1, 1, 'kept']]}}})
        mv = L.moves(p)
        self.assertEqual(mv[0].tolist(), [6, 2.5, 5])
        self.assertEqual(mv[1].tolist(), [0, 0, 0])

    def test_script_rules_of_kronos(self):
        s = L.script(PROJ, [('m1', [0, -5.5, 3], '', 100), ('m2', [1, 2, 3], 'd1', 50)])
        self.assertEqual(s.count('bw_lk_add("'), 2)
        self.assertIn('level.gp_imp_t_base', s)
        self.assertNotRegex(s, r'[(, ]0[,);]')
        self.assertNotRegex(s, r'[(,] -\d')
        self.assertNotRegex(s, r'foreach \((level|self)\.')

    def test_original_look_hides_stand_ins_only(self):
        r = [('m1', [1, 2, 3], '', 100)]
        a, b = L.script(PROJ, r), L.script(PROJ, r, original=True)
        self.assertNotIn('bw_lk_props', a)
        self.assertIn('level.gp_imp_t_ip_props.size - level.gp_imp_t_ip_nm', b)
        self.assertNotRegex(b, r'[(, ]0[,);]')

    def test_sharper_look_is_a_switch(self):
        s = L.script(PROJ, [('bw_real_t_00_01', [1, 2, 3], '', 100)], original=True)
        self.assertIn('getdvar("bw_look_hd", "0") != level.bw_lk_hd', s)
        self.assertIn('level.bw_lk_hd = "0";', s)                            # a match starts with the original look
        self.assertEqual(s.count('bw_lk_add("'), 1)

    def test_pictures_are_in_range(self):
        for name, th in L.THEMES.items():
            self.assertEqual(set(th), set(L.PARTS), name)
        c, h, g = L.picture(L.THEMES['castle']['wall'], 1, 128)
        self.assertEqual(c.shape, (128, 128, 3))
        self.assertTrue(0 <= c.min() and c.max() <= 1 and 0 <= g.min() and g.max() <= 1 and np.isfinite(h).all())


class Install(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.out, self.k = os.path.join(t.name, 'ff'), os.path.join(t.name, 'cod25', 'kronos')
        os.makedirs(os.path.join(self.out, 'bw_look_t'))
        os.makedirs(os.path.join(self.k, 'mods', 'other'))
        for p, j in ((os.path.join(self.out, 'bw_look_t', 'look.json'), {'map': 'imp_t'}), (os.path.join(self.k, 'mods.json'), {'enabled': {'other': True}})):
            with open(p, 'w') as f:
                json.dump(j, f)
        open(os.path.join(t.name, 'cod25', 'd3dcompiler_47.dll'), 'w').close()
        import map_import
        self.mi = mock.patch.multiple(map_import, mod_dir=lambda p: t.name, live_dir=lambda p: self.live, switch=mock.Mock())
        self.live = os.path.join(t.name, 'live')
        self.mi.start()
        self.addCleanup(self.mi.stop)

    def on(self):
        with open(os.path.join(self.k, 'mods.json')) as f:
            return json.load(f)['enabled']

    def test_in_and_out_with_backup(self):
        with mock.patch.object(G, 'running', lambda: False):
            G.install(PROJ, self.k, True, self.out, log=lambda *a: None)
            self.assertEqual(self.on(), {'other': True, 'bw_look_t': True})
            self.assertTrue(os.path.isfile(os.path.join(self.k, 'mods', 'bw_look_t', 'look.json')))
            with mock.patch.object(G.time, 'strftime', lambda f: 'later'):
                b = G.install(PROJ, self.k, False, self.out, log=lambda *a: None)
        self.assertEqual(self.on(), {'other': True})
        self.assertFalse(os.path.isdir(os.path.join(self.k, 'mods', 'bw_look_t')))
        self.assertTrue(os.path.isfile(os.path.join(b, 'bw_look_t', 'look.json')))
        self.assertTrue(os.path.isdir(os.path.join(self.k, 'mods', 'other')))

    def test_never_while_bo7_runs_or_without_the_loader(self):
        with mock.patch.object(G, 'running', lambda: True), self.assertRaises(RuntimeError):
            G.install(PROJ, self.k, True, self.out)
        os.remove(os.path.join(os.path.dirname(self.k), 'd3dcompiler_47.dll'))
        with mock.patch.object(G, 'running', lambda: False), self.assertRaises(RuntimeError):
            G.install(PROJ, self.k, True, self.out)
        self.assertEqual(self.on(), {'other': True})

    def test_look_and_walls_need_one_script(self):
        for d, n, s in ((self.live, 'zm_blackwing_import_imp_t.gsc', 'a()\n{\n}\n'), (os.path.join(self.out, 'bw_look_t'), 'zm_blackwing_look_imp_t.gsc', '// x\n#using q;\nb()\n{\n}\n')):
            os.makedirs(os.path.join(d, 'scripts'))
            Path(d, 'scripts', n).write_text(s)
        with mock.patch.object(G, 'running', lambda: False):
            G.install(PROJ, self.k, True, self.out, log=lambda *a: None)
        self.assertEqual(Path(self.live, 'scripts', 'zm_blackwing_import_imp_t.gsc').read_text().split(), 'a() { } b() { }'.split())
        self.assertEqual(os.listdir(os.path.join(self.k, 'mods', 'bw_look_t', 'scripts')), [])
        self.assertTrue(os.path.isfile(os.path.join(self.out, 'bw_look_t', 'scripts', 'zm_blackwing_look_imp_t.gsc')))

    def test_bo3_name(self):
        self.assertEqual(G.guess_bo3({'map': 'imp_kino_lf_v2'}), 'zm_theater')
        self.assertEqual(G.guess_bo3({'map': 'my_map'}), '')


class Guns(unittest.TestCase):
    def test_table(self):
        all_ = [k for p in P.PACKS.values() for k in p]
        self.assertEqual(len(all_), len(set(all_)))
        self.assertGreaterEqual(len(all_), 87)
        for p in P.PACKS.values():
            for k, g in p.items():
                self.assertEqual(len(g), 10, k)
                self.assertIn(g[2], 'rtwafsm', k)
                self.assertTrue(re.fullmatch(r'[a-z0-9_]+', k))

    def test_script_has_only_built_guns(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, 'bw_guns_rifles'))
            with open(os.path.join(d, 'bw_guns_rifles', 'guns.json'), 'w') as f:
                json.dump({'kn44': {'muzzle': [20, 0, 3], 'sight': 4.5, 'back': -9.0}}, f)
            p, n = P.script(d)
            s = Path(p).read_text(encoding='utf-8')
        self.assertEqual(n, 1)
        self.assertIn('bw_rg_add("kn44", "KN-44"', s)
        self.assertNotIn('//GUNS', s)
        self.assertNotIn('bw_rg_add("galil"', s)      # its name stays in the class page's number list


class Start(unittest.TestCase):
    def test_installed_packs_are_start_weapons(self):
        import class_core as K
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(K.real_guns(d), [])
            os.makedirs(os.path.join(d, 'bw_guns_wonder'))
            with open(os.path.join(d, 'bw_guns_wonder', 'guns.json'), 'w') as f:
                json.dump({'raygun': {'shown': 'Ray Gun'}, 'thundergun': {'shown': 'Thunder Gun'}}, f)
            self.assertEqual(K.real_guns(d), [('Ray Gun (real BO3 model)', '', '@g:raygun')])


class Maps(unittest.TestCase):
    def test_only_real_maps(self):
        src = mock.Mock()
        src.rows.return_value = [{'zone': 'zone\\' + z + '.ff', 'bytes': 5} for z in ('zm_zod', 'zm_zod_patch', 'mp_sector', 'zm_common', 'cp_mi_sing_vengeance', 'en_zm_zod')]
        self.assertEqual(set(A.maps(src)), {'zm_zod', 'mp_sector', 'cp_mi_sing_vengeance'})

    def test_build_says_when_it_is_finished(self):
        with mock.patch.object(A, 'plan_of', lambda *a: None), mock.patch.object(A, 'glb_of', lambda *a: None), mock.patch.object(A, 'say', lambda *a: None):
            self.assertEqual(A.build(['zm_zod'], '.', 1, 0), 0)


if __name__ == '__main__':
    unittest.main()
