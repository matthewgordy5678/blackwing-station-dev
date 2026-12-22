"""Tests of the multiplayer map reader (map_port/mp_source.py) and its place in the one-click tool. A small made-up BO3 Mod Tools
folder, no game, no linker. Run: py -3.12 -B tools\\test_mp_source.py   (temp folders stay where BW_TEST_TMP says)"""
import collections
import json
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
TOOLS = os.environ.get('BW_TOOLS') or (HERE if os.path.isfile(os.path.join(HERE, 'own_map_rows.py')) else r'C:\BO7 Kronos\blackwing_bo7_prototype\tools')
os.environ['BW_TOOLS'] = TOOLS
sys.path.insert(1, TOOLS)
import numpy as np  # noqa: E402
from map_port import convert, env, mp_source as M, pipeline  # noqa: E402

TMP = os.environ.get('BW_TEST_TMP') or r'F:\bw_p0_run\oneclick_tests'
QUIET = lambda *a: None  # noqa: E731


def box(x0, y0, z0, x1, y1, z1, mat, layer='', contents=''):
    """a Radiant brush, sides wound like the ones of the stock maps"""
    f = [((x0, y1, z1), (x1, y1, z1), (x1, y0, z1)), ((x0, y0, z0), (x1, y0, z0), (x1, y1, z0)), ((x0, y0, z1), (x1, y0, z1), (x1, y0, z0)),
         ((x1, y0, z1), (x1, y1, z1), (x1, y1, z0)), ((x1, y1, z1), (x0, y1, z1), (x0, y1, z0)), ((x0, y1, z1), (x0, y0, z1), (x0, y0, z0))]
    s = '{\n' + ('layer "%s"\n' % layer if layer else '') + ('contents %s;\n' % contents if contents else '')
    for t in f:
        s += ' '.join('( %g %g %g )' % p for p in t) + ' %s 64 64 0 0 0 0 lightmap_gray 16384 16384 0 0 0 0\n' % mat
    return s + '}\n'


def ent(body='', **k):
    return '{\n' + ''.join('"%s" "%s"\n' % q for q in k.items()) + body + '}\n'


PATCH = '''{
  %s
  {
  contents weaponClip detail;
  toolFlags;
   ground_mat
   lightmap_gray
   3 3 16 8
   (
    v 0 0 0 t 0 0 0 0
    v 0 100 0 t 0 1024 0 0
    v 0 200 0 t 0 2048 0 0
   )
   (
    v 100 0 0 t 1024 0 0 0
    v 100 100 40 t 1024 1024 0 0
    v 100 200 0 t 1024 2048 0 0
   )
   (
    v 200 0 0 t 2048 0 0 0
    v 200 100 0 t 2048 1024 0 0
    v 200 200 0 t 2048 2048 0 0
   )
  }
 }
'''
MODEL = '''MODEL
VERSION 6
NUMBONES 1
BONE 0 -1 "tag_origin"
NUMVERTS 3
VERT 0
OFFSET 0.0 0.0 0.0
VERT 1
OFFSET 10.0 0.0 0.0
VERT 2
OFFSET 0.0 10.0 0.0
NUMFACES 1
TRI 0 0 0 0
VERT 0
NORMAL 0 0 1
UV 1 0.0 0.0
VERT 1
NORMAL 0 0 1
UV 1 1.0 0.0
VERT 2
NORMAL 0 0 1
UV 1 0.0 1.0
NUMOBJECTS 1
OBJECT 0 "crate"
NUMMATERIALS 1
MATERIAL 0 "crate_mat" "Lambert" "x.tif"
'''
GDT = '''{
\t"crate_white" ( "xmodel.gdf" )
\t{
\t\t"filename" "props\\\\crate_lod0.xmodel_export"
\t\t"skinOverride" "crate_mat crate_white_mat\\r\\n"
\t}
\t"crate_white_mat" ( "material.gdf" )
\t{
\t\t"materialType" "lit"
\t\t"colorMap" "i_ground"
\t}
\t"ground_mat" ( "material.gdf" )
\t{
\t\t"materialType" "lit_micro_tile_blend"
\t\t"colorMap" "i_ground"
\t}
\t"metal_clip" ( "material.gdf" )
\t{
\t\t"materialType" "tools_blend"
\t}
\t"i_ground" ( "image.gdf" )
\t{
\t\t"baseImage" "texture_assets\\\\ground_c.png"
\t}
}
'''


def tools_folder(extra=''):
    os.makedirs(TMP, exist_ok=True)
    r = tempfile.mkdtemp(prefix='mpsrc_', dir=TMP)

    def w(p, t):
        p = os.path.join(r, *p.split('/'))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8', newline='\n') as f:
            f.write(t)
    w('map_source/mp/mp_tiny.map', 'iwmap 4\n"000_Global" flags active\n"000_Global/old" flags hidden ignore\n' +
      ent(box(-512, -512, -16, 512, 512, 0, 'ground_mat') + box(-9000, -9000, 4000, 9000, 9000, 4100, 'sky') + box(0, 0, 0, 9, 9, 9, 'ground_mat', '000_Global/old')
          + box(300, 0, 0, 310, 100, 80, 'metal_clip') + box(-300, 0, 0, -290, 100, 80, 'clip_missile') + PATCH % 'mesh' + PATCH % 'curve',
          classname='worldspawn', vsky='mp_tiny_sky', note='maps/mp/mp_tiny.d3dbsp')
      + ent(classname='mp_tdm_spawn', origin='10 20 8', angles='0 90 0') + ent(classname='mp_ctf_spawn_allies', origin='-50 0 8')
      + ent(classname='mp_tdm_spawn_axis_start', origin='80 0 8')
      + ent(box(0, 0, 0, 40, 40, 40, 'ground_mat'), classname='script_brushmodel', script_gameobjectname='koth', targetname='wall_koth')
      + ent(box(100, 100, 0, 140, 140, 40, 'ground_mat'), classname='script_brushmodel', targetname='shutter')
      + ent(box(-600, -600, -200, 600, -500, 200, 'trigger'), classname='trigger_out_of_bounds')
      + ent(classname='script_origin', targetname='heli_start', origin='0 0 900') + ent(classname='script_origin', targetname='flag_primary', origin='0 0 0')
      + ent(classname='node_negotiation_begin', target='auto7', origin='1 2 3') + ent(classname='node_negotiation_end', targetname='auto7', origin='1 2 60')
      + ent(classname='misc_model', model='crate_white', origin='100 0 0', angles='0 90 0', modelscale='2') + ent(classname='misc_model', model='not_there', origin='0 0 0')
      + ent(classname='light', origin='0 0 200', radius='300', _color='1 0.5 0') + ent(classname='trigger_hurt', targetname='pit', origin='0 0 -500')
      + ent(classname='misc_prefab', model='_prefabs/mp/room.map', origin='1000 0 0', angles='0 90 0')
      + ent(classname='misc_prefab', model='_prefabs/mp/gone.map', origin='0 0 0') + ent(classname='misc_prefab', model='../../../outside.map', origin='0 0 0') + extra)
    w('map_source/_prefabs/mp/room.map', 'iwmap 4\n' + ent(box(0, 0, 0, 100, 20, 60, 'ground_mat'), classname='worldspawn') + ent(classname='misc_model', model='crate_white', origin='10 0 0'))
    w('outside.map', 'iwmap 4\n' + ent(classname='script_struct', targetname='stolen'))
    w('model_export/props/crate_lod0.xmodel_export', MODEL)
    w('model_export/props.gdt', GDT)
    w('usermaps/mp_tiny/zone_source/mp_tiny.zone', '>class,mp_mod_level\ngfx_map,maps/mp/mp_tiny.d3dbsp\nscriptparsetree,scripts/mp/mp_tiny.gsc\nscriptparsetree,scripts/mp/gametypes/_x.gsc\n'
      'material,compass_map_mp_tiny\nsound,mp_tiny\nxcam,ui_cam_endgame_mp_tiny\nrawfile,vision/mp_tiny.vision\n')
    from PIL import Image
    os.makedirs(os.path.join(r, 'texture_assets'), exist_ok=True)
    Image.new('RGB', (2048, 64), (90, 80, 70)).save(os.path.join(r, 'texture_assets', 'ground_c.png'))
    return r


def ents_of(p):
    from bo3_whole_map_to_ff import entities
    return entities(p)


class Names(unittest.TestCase):
    def test_zm_name(self):
        self.assertEqual(M.zm_name('mp_combine'), 'zm_combine')
        self.assertEqual(M.zm_name('mp_town', {'zm_town'}), 'zm_town_mp')
        for bad in ('zm_town', 'mp_', 'mp_../x', 'MP_Town', ''):
            self.assertRaises(env.Stop, M.zm_name, bad)
        self.assertRaises(env.Stop, M.zm_name, 'mp_a', {'zm_a', 'zm_a_mp'})

    def test_only_its_own_name_changes(self):
        f = M.renamer('mp_town', 'zm_town')
        self.assertEqual(f('maps/mp/mp_town.d3dbsp'), 'maps/zm/zm_town.d3dbsp')
        self.assertEqual(f('scripts\\mp\\mp_town_fx.gsc'), 'scripts\\zm\\zm_town_fx.gsc')
        for keep in ('mp_townhall', 'xmp_town', 'maps/mp/mp_other.d3dbsp', 'compass_map_mp_town'):
            self.assertEqual(f(keep), keep)

    def test_zone(self):
        t, gone, kept = M.rename_zone('>class,mp_level\ncol_map,maps/mp/mp_a.d3dbsp\nscriptparsetree,scripts/mp/mp_a.gsc\nscriptparsetree,scripts/mp/_util.gsc\n'
                                      'include,mp_a_bitfields\nrawfile,vision/mp_a.vision\n// mp_a stays in a comment\n', 'mp_a', 'zm_a')
        self.assertIn('>class,zm_level', t)
        self.assertIn('col_map,maps/zm/zm_a.d3dbsp', t)
        self.assertIn('scripts/zm/zm_a.gsc', t)
        self.assertNotIn('_util', t)
        self.assertEqual(len(gone), 2)
        self.assertEqual(kept, ['rawfile,vision/mp_a.vision'])


class Strip(unittest.TestCase):
    def test_what_goes_and_what_stays(self):
        for e in ({'classname': 'mp_dom_spawn_flag_a'}, {'classname': 'mp_global_intermission'}, {'classname': 'trigger_out_of_bounds_new'},
                  {'classname': 'script_model', 'targetname': 'bombzone_dem'}, {'classname': 'x', 'targetname': 'koth_zone_center'}, {'classname': 'x', 'targetname': 'flag_primary'},
                  {'classname': 'x', 'targetname': 'remoteMissileSpawn'}, {'classname': 'script_brushmodel', 'script_gameobjectname': 'escort'}, {'classname': 'x', 'targetname': 'pickup_item'}):
            self.assertTrue(M.mp_only(e), e)
        for e in ({'classname': 'trigger_hurt'}, {'classname': 'script_brushmodel', 'targetname': 'elevator'}, {'classname': 'node_negotiation_begin'}, {'classname': 'info_player_start'},
                  {'classname': 'x', 'targetname': 'flagpole'}, {'classname': 'x', 'targetname': 'helipad_light'}, {'classname': 'x', 'targetname': 'domino'}, {'classname': 'x', 'targetname': 'ballroom_door'}):
            self.assertIsNone(M.mp_only(e), e)


class Shapes(unittest.TestCase):
    def test_brush_looks_out_and_has_its_size(self):
        with tempfile.TemporaryDirectory(dir=TMP if os.path.isdir(TMP) else None) as d:
            p = os.path.join(d, 'a.map')
            with open(p, 'w') as f:
                f.write(ent(box(0, 0, 0, 10, 20, 30, 'm'), classname='worldspawn'))
            b = M.read_map(p)[0]['brushes'][0]
        sides, corners = M.brush_mesh(b)
        self.assertEqual((corners.min(0).tolist(), corners.max(0).tolist()), ([0, 0, 0], [10, 20, 30]))
        self.assertEqual(len(sides), 6)
        area = 0
        for _m, v, n, _uv, f in sides:
            for t in f:
                g = np.cross(v[t[1]] - v[t[0]], v[t[2]] - v[t[0]])
                area += np.linalg.norm(g) / 2
                self.assertGreater(g @ n[0], 0)                                # wound to the outside
                self.assertGreater(n[0] @ (v[t].mean(0) - [5, 10, 15]), 0)
        self.assertAlmostEqual(area, 2 * (200 + 300 + 600))

    def test_curve_goes_through_its_bezier_middle(self):
        P = np.zeros((3, 3, 5))
        P[..., 0], P[..., 1] = np.meshgrid([0, 100, 200], [0, 100, 200], indexing='ij')
        P[1, 1, 2] = 40
        Q = M.bezier(P, 4)
        self.assertEqual(Q.shape, (5, 5, 5))
        self.assertAlmostEqual(Q[2, 2, 2], 10.0)                              # 40 * 1/2 * 1/2
        self.assertTrue(np.allclose(Q[0, 0], P[0, 0]) and np.allclose(Q[-1, -1], P[-1, -1]))

    def test_terrain_looks_up(self):
        rows = [[[x, y, 0, 0, 0] for y in (0, 10)] for x in (0, 10)]
        for r in (rows, rows[::-1]):
            _v, n, _uv, _f = M.patch_mesh({'kind': 'mesh', 'rows': r})
            self.assertTrue((n[:, 2] > .99).all())


class Whole(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tools_folder()
        cls.out = os.path.join(cls.root, '_out')
        cls.glb = M.make('mp_tiny', os.path.join(cls.root, 'none'), cls.out, cls.root, jobs=1, log=QUIET)
        cls.base = cls.glb[:-4]
        with open(cls.base + '.mp_source.json', encoding='utf-8') as f:
            cls.info = json.load(f)
        cls.ents = ents_of(cls.base + '.map_ents')
        import bo3_map_room_to_ff as R
        cls.R, cls.map = R, R.Map(cls.glb)
        cls.nodes = {n['name']: n for n in cls.map.j['nodes']}

    def shape(self, name):
        nd = self.nodes[name]
        G = self.R.matrix(nd)
        v = np.concatenate([self.map.acc(q['attributes']['POSITION']) for q in self.map.j['meshes'][nd['mesh']]['primitives']])
        v = v @ G[:3, :3].T + G[:3, 3]
        return v.min(0).round(2).tolist(), v.max(0).round(2).tolist()

    def test_folder_and_names(self):
        self.assertTrue(self.glb.replace('\\', '/').endswith('bo3_map_zm_tiny/bo3/maps/zm_tiny.glb'))
        w = next(e for e in self.ents if e['classname'] == 'worldspawn')
        self.assertEqual((w['note'], w['vsky']), ('maps/zm/zm_tiny.d3dbsp', 'mp_tiny_sky'))
        self.assertEqual(self.info['kept_names'], {'vsky mp_tiny_sky': 1})

    def test_no_multiplayer_thing_is_left(self):
        self.assertEqual(M.leftovers(self.ents), [])
        self.assertFalse([e for e in self.ents if e['classname'].startswith('mp_')])
        self.assertTrue({'trigger_hurt', 'node_negotiation_begin', 'script_brushmodel'} <= {e['classname'] for e in self.ents})
        self.assertFalse(any('stolen' in e.values() for e in self.ents))
        self.assertFalse(any(k in e for e in self.ents for k in M.INSIDE))

    def test_hints(self):
        s = self.info['spawns']
        self.assertEqual(len(s), 3)
        self.assertEqual((s[0]['mode'], s[0]['yaw'], s[1]['team'], s[2]['start'], s[2]['team']), ('tdm', 90, 'allies', True, 'axis'))
        self.assertEqual(self.info['out_of_bounds'], [[-600, -600, -200, 600, -500, 200]])
        self.assertEqual(self.info['traversals'], [{'begin': [1, 2, 3], 'end': [1, 2, 60]}])

    def test_shapes(self):
        lo, hi = self.shape('world/ground_mat')
        self.assertEqual((lo[0], lo[2]), (-512, -16))
        self.assertEqual(hi, [1000, 512, 60])                                 # the room prefab, turned by 90 degrees: 980..1000 x 0..100
        self.assertEqual(self.shape('world_clip/bw_clip_player'), ([300, 0, 0], [310, 100, 80]))
        self.assertFalse(any('sky' in n or 'trigger' in n for n in self.nodes))
        self.assertEqual([n for n in self.nodes if n.startswith('brushmodel')], ['brushmodel_1/ground_mat'])
        self.assertEqual(self.shape('brushmodel_1/ground_mat'), ([100, 100, 0], [140, 140, 40]))
        self.assertEqual(next(e for e in self.ents if e.get('targetname') == 'shutter')['model'], '*1')

    def test_props_scale_turn_and_colour(self):
        self.assertEqual(self.shape('smodel_0'), ([80, 0, 0], [100, 20, 0]))
        self.assertEqual(self.shape('smodel_1'), ([990, 10, 0], [1000, 20, 0]))
        self.assertEqual(self.info['missing_models'], {'not_there': 1})
        self.assertIn('crate_white_mat', self.map.mats)
        self.assertNotIn('crate_mat', self.map.mats)

    def test_materials(self):
        g, c = self.map.mats['ground_mat'], self.map.mats['bw_clip_player']
        self.assertEqual((g['alpha'], c['alpha']), ('opaque', 'blend'))
        from PIL import Image
        with Image.open(self.map.img(g['albedo']['path'])) as im:
            self.assertEqual(im.size, (1024, 32))

    def test_lights_zone_and_notes(self):
        with open(self.base + '.lights.json', encoding='utf-8') as f:
            self.assertEqual(json.load(f)['lights'][0]['_color'], '1 0.5 0')
        with open(os.path.join(os.path.dirname(self.base), '..', 'zone_source', 'zm_tiny.zone'), encoding='utf-8') as f:
            t = f.read()
        self.assertNotIn('gametypes', t)
        self.assertNotIn('xcam', t)
        self.assertEqual({k.split(':')[0] for k in self.info['notes']}, {'prefab not found'})
        self.assertEqual(sum(self.info['notes'].values()), 2)                  # the missing one and the one that points out of map_source

    def test_the_walk_grid_accepts_it(self):
        import bo3_solid_map as S
        S.np, S.R = np, self.R
        fl, fu = S.grids(self.map, [-600, -600, -100], [600, 600, 300], log=QUIET)
        seen, _ = S.walk(fl, fu, [-600, -600, -100], [-200, -200, 8])
        self.assertGreater(len(seen), 700)

    def test_same_again(self):
        o = os.path.join(self.root, '_out2')
        M.make('mp_tiny', os.path.join(self.root, 'none'), o, self.root, jobs=1, log=QUIET)
        for x in ('.glb', '.map_ents', '.materials.json', '.mp_source.json'):
            with open(self.base + x, 'rb') as a, open(os.path.join(o, 'bo3_map_zm_tiny', 'bo3', 'maps', 'zm_tiny' + x), 'rb') as b:
                self.assertEqual(a.read(), b.read(), x)

    def test_from_export(self):
        """an exported mp_ map: only the shapes of multiplayer things go, the source stays as it is"""
        ex = os.path.join(self.root, '_ex')
        d = os.path.join(ex, 'bo3_stock_mp_two', 'bo3', 'maps')
        os.makedirs(d, exist_ok=True)
        import shutil
        for x in ('.glb', '.materials.json'):
            shutil.copy(self.base + x, os.path.join(d, 'mp_two' + x))
        shutil.copytree(os.path.join(os.path.dirname(self.base), '..', 'images'), os.path.join(d, '..', 'images'))
        M.write_ents(os.path.join(d, 'mp_two.map_ents'), [{'classname': 'worldspawn'}, {'classname': 'mp_tdm_spawn', 'origin': '0 0 0'},
                                                          {'classname': 'script_brushmodel', 'script_gameobjectname': 'koth', 'model': '*1'}])
        with open(os.path.join(d, 'mp_two.glb'), 'rb') as f:
            before = f.read()
        g = M.make('mp_two', ex, os.path.join(ex, '_o'), self.root, jobs=1, log=QUIET)
        n = {q['name']: q for q in self.R.Map(g).j['nodes']}
        self.assertNotIn('mesh', n['brushmodel_1/ground_mat'])
        self.assertIn('mesh', n['world/ground_mat'])
        m = self.R.Map(g)
        self.assertTrue(os.path.isfile(m.img(m.mats['ground_mat']['albedo']['path'])))
        self.assertEqual([e['classname'] for e in ents_of(g[:-4] + '.map_ents')], ['worldspawn'])
        with open(os.path.join(d, 'mp_two.glb'), 'rb') as f:
            self.assertEqual(f.read(), before)


class Bad(unittest.TestCase):
    def test_unknown_map_and_folder(self):
        r = tools_folder()
        self.assertRaises(env.Stop, M.make, 'mp_nope', r, r, r, None, 1, QUIET)
        self.assertRaises(env.Stop, M.Project, os.path.join(r, 'empty'))

    def test_prefab_inside_itself_ends(self):
        r = tools_folder(ent(classname='misc_prefab', model='_prefabs/mp/loop.map', origin='0 0 0'))
        with open(os.path.join(r, 'map_source', '_prefabs', 'mp', 'loop.map'), 'w') as f:
            f.write(ent(classname='misc_prefab', model='_prefabs/mp/loop.map', origin='1 0 0'))
        n = collections.Counter()
        prj = M.Project(r)
        M.expand(prj, prj.maps()['mp_tiny'], n)
        self.assertTrue(any('inside itself' in k for k in n))


class Hook(unittest.TestCase):
    """mp_x in the one-click tool, with a stand-in for the Zombies part"""

    def setUp(self):
        self.root = tools_folder()
        self.ex = os.path.join(self.root, 'gw')
        self.E = env.Env(game=os.path.join(self.root, 'game'), work=os.path.join(self.root, 'w'), tools=TOOLS, exports=self.ex, receipts=os.path.join(self.root, 'r'),
                         busy=lambda: [], mod_tools=self.root)
        self.calls = []
        self.rep = {'result': 'PASS', 'rows': []}

        def scaffold(maps, name, out, zones=0, log=None, **k):
            import shutil
            self.calls.append((name, k))
            d = os.path.join(out, 'gw', 'bo3_map_' + name, 'bo3', 'maps')
            os.makedirs(d)
            for x in ('.glb', '.map_ents', '.materials.json'):
                shutil.copy(os.path.join(maps, name + x), d)
            return [], [], {'handoff': 'h', 'report': self.rep}
        self.was = sys.modules.get('mp_to_zm')
        sys.modules['mp_to_zm'] = types.SimpleNamespace(scaffold_folder=scaffold, PlanError=type('PlanError', (Exception,), {}))

    def tearDown(self):
        sys.modules.pop('mp_to_zm')
        if self.was:
            sys.modules['mp_to_zm'] = self.was

    def test_becomes_a_normal_source_and_is_not_made_twice(self):
        self.assertEqual(convert.multiplayer(self.E), {'mp_tiny': 'mod tools'})
        self.assertIn('mp_tiny', [m['map'] for m in pipeline.catalog(self.E)])
        self.assertEqual(convert.from_multiplayer(self.E, 'mp_tiny', QUIET), 'zm_tiny')
        self.assertEqual(list(convert.exports(self.E)), ['zm_tiny'])
        self.assertEqual(convert.from_multiplayer(self.E, 'mp_tiny', QUIET), 'zm_tiny')
        self.assertEqual(self.calls, [('zm_tiny', {})])
        self.assertEqual(convert.from_multiplayer(self.E, 'mp_tiny', QUIET, rebuild=True), 'zm_tiny')
        self.assertEqual(len(self.calls), 2)
        self.assertTrue([d for d in os.listdir(os.path.join(self.ex, '_mp_zombies')) if '.old_' in d])   # the older one is kept

    def test_a_real_zombies_map_is_never_replaced(self):
        d = os.path.join(self.ex, 'bo3_map_zm_tiny')
        os.makedirs(d)
        self.assertRaises(env.Stop, convert.from_multiplayer, self.E, 'mp_tiny', QUIET)
        self.assertEqual(os.listdir(d), [])

    def test_wrong_wishes(self):
        self.assertRaises(env.Stop, convert.from_multiplayer, self.E, 'mp_nope', QUIET)
        self.assertRaises(env.Stop, convert.from_multiplayer, self.E, 'mp_tiny', QUIET, False, 'all')
        self.assertRaises(env.Stop, pipeline.run, self.E, 'mp_../x', QUIET)

    def test_a_failed_test_walk_leaves_no_map(self):
        for rep, said in (({'result': 'FAIL', 'rows': [{'check': 'closed doors hold', 'found': '3 ways around', 'ok': False}]}, '3 ways around'), ({}, 'No result')):
            self.rep = rep
            with self.assertRaisesRegex(env.Stop, said):
                convert.from_multiplayer(self.E, 'mp_tiny', QUIET)
            self.assertEqual(convert.exports(self.E), {})
            __import__('time').sleep(1.1)                 # the report folder carries the time

    def test_ghosts_maps_take_the_same_way(self):
        import shutil
        real = os.path.join(self.root, 'ghosts')
        os.makedirs(real)
        self.E.ghosts = real
        made = convert.from_multiplayer(self.E, 'mp_tiny', QUIET)
        src = convert.exports(self.E)[made][:-4]

        class Bad(Exception):
            pass

        def take(name, path, out, log=None):
            os.makedirs(out)
            for x in ('.glb', '.map_ents', '.materials.json'):
                shutil.copy(src + x, os.path.join(out, 'zm_town' + x))
            return os.path.join(out, 'zm_town.glb')
        was = sys.modules.get('import_sources')
        sys.modules['import_sources'] = types.SimpleNamespace(ghosts_maps=lambda f: {'mp_alien_town': 'x.obj', 'mp_tiny': 'y.obj'}, ghosts_import=take, SourceError=Bad)
        try:
            self.assertEqual(convert.multiplayer(self.E), {'mp_alien_town': 'Ghosts export', 'mp_tiny': 'mod tools'})      # BO3 goes first
            self.assertEqual(convert.from_multiplayer(self.E, 'mp_alien_town', QUIET, mode='zombies'), 'zm_town')
            self.assertEqual(self.calls[-1], ('zm_town', {'mode': 'zombies'}))
            sys.modules['import_sources'] = types.SimpleNamespace(SourceError=Bad)          # an older import_sources.py
            self.assertEqual(convert.multiplayer(self.E), {'mp_tiny': 'mod tools'})
        finally:
            sys.modules.pop('import_sources')
            if was:
                sys.modules['import_sources'] = was

    def test_a_plan_that_fails_leaves_no_map(self):
        P = sys.modules['mp_to_zm'].PlanError

        def no(*a, **k):
            raise P('too small')
        sys.modules['mp_to_zm'].scaffold_folder = no
        with self.assertRaisesRegex(env.Stop, 'too small'):
            convert.from_multiplayer(self.E, 'mp_tiny', QUIET)
        self.assertEqual(convert.exports(self.E), {})


if __name__ == '__main__':
    unittest.main()
