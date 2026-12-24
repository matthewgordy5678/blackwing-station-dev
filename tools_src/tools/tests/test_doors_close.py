"""a closed door closes the whole opening: width from the door's own brush, else measured + one grid cell at each side; the script's row carries it"""
import os, sys, types, unittest
from unittest import mock
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, '..', '..', '..', '..', 'tools'), os.path.dirname(HERE)):
    if os.path.isdir(p):
        sys.path.insert(0, os.path.abspath(p))
import importlib
for n in ('bo3_own_map_things', 'bo3_own_map_script', 'bo3_own_map'):          # a module of the live folder puts that folder first again
    sys.path.insert(0, os.path.dirname(HERE))
    importlib.import_module(n)
import bo3_own_map_things as T, bo3_own_map_script as X, bo3_own_map as M


class D(unittest.TestCase):
    def doors(s, slabs, op):
        r = {'doors': [{'id': 'a', 'openings': op, 'cost': 750, 'electric': False, 'at': [[0, 0, 40]]}], 'map': 'zm_t'}
        with mock.patch.object(T, 'door_slabs', lambda g, q: slabs), mock.patch.object(M, 'glb_of', lambda m: 'x.glb'):
            M.close_doors(types.SimpleNamespace(map='zm_t'), r, types.SimpleNamespace(floor=lambda *a, **k: 4))
        return r

    def test_the_brush_wins(s):
        o = s.doors({'a': ('x', 0.0, 1024.0, 0.0, 256.0)}, [{'along': 'x', 'pos': [-10, 1024], 'width': 224, 'z': -2.0}])['doors'][0]['openings']
        s.assertEqual(o, [{'along': 'x', 'pos': [0.0, 1024.0], 'width': 256, 'z': -2.0, 'hold': 256}])

    def test_a_door_without_a_measured_opening_gets_one(s):
        o = s.doors({'a': ('y', 5.0, 6.0, 0.0, 256.0)}, [])['doors'][0]['openings']; s.assertEqual((o[0]['z'], o[0]['hold']), (4.0, 256))

    def test_no_brush(s):
        o = s.doors({}, [{'along': 'y', 'pos': [1, 2], 'width': 96, 'z': 0}])['doors'][0]['openings'][0]; s.assertEqual((o['width'], o['hold']), (96, 160))

    def test_two_openings_stay(s):
        two = [{'along': 'y', 'pos': [1, 2], 'width': 96, 'z': 0}, {'along': 'y', 'pos': [9, 2], 'width': 96, 'z': 0}]
        s.assertEqual([q['pos'] for q in s.doors({'a': ('x', 0, 0, 0, 256)}, two)['doors'][0]['openings']], [[1, 2], [9, 2]])

    def test_strips_stay(s):
        r = {'doors': [{'id': 'a', 'openings': [{'pos': [1, 2], 'width': 96, 'z': 0}], 'strips': [[0, 0, 0, 200, 'x']]}]}
        with mock.patch.object(T, 'door_slabs', lambda g, q: {'a': ('x', 0, 0, 0, 256)}), mock.patch.object(M, 'glb_of', lambda m: 'x.glb'):
            M.close_doors(types.SimpleNamespace(map='zm_t'), r, None)
        s.assertEqual(r['doors'][0]['openings'], [{'pos': [1, 2], 'width': 96, 'z': 0}])

    def test_the_row_in_the_script(s):
        r = {'map': 'zm_t', 'host': 'zm_sat_firefly', 'title': 't', 'things': {}, 'props': [], 'power': None, 'start': [0, 0, 0], 'start_floor': 0, 'floor_box': [-500, -500, 0, 500, 500, 100],
             'doors': [{'id': 'a', 'cost': 750, 'electric': False, 'at': [[0, 0, 0]], 'openings': [{'along': 'x', 'pos': [0, 100], 'width': 64, 'z': 0, 'hold': 128}]}]}
        plan = {'floors': [], 'walls': [], 'points': [[0, 60, 0], [0, 140, 0]], 'links': [[1], [0]], 'guard': [], 'guard_box': [0, 0, 0]}
        t = X.data(0, r, plan, [], (0, 0, 0)); s.assertIn('bw_kib_door("a", 750, 1, level.bw_kia_z, 100, level.bw_kia_z, 128, "', t)

    def test_strips_all_ask_the_price(s):
        """a converted door made of strips: each row holds, none is offered for nothing (the game offers the nearest row), the leaves are drawn once"""
        r = {'map': 'zm_t', 'host': 'zm_sat_firefly', 'title': 't', 'things': {}, 'props': [], 'power': None, 'start': [0, 0, 0], 'start_floor': 0, 'floor_box': [-500, -500, 0, 500, 500, 100],
             'doors': [{'id': 'a', 'cost': 750, 'electric': False, 'at': [[0, 0, 0]], 'openings': [], 'strips': [[0, 100, 0, 200, 'x'], [0, 160, 0, 200, 'x']]}]}
        plan = {'floors': [], 'walls': [], 'points': [[0, 40, 0], [0, 240, 0]], 'links': [[1], [0]], 'guard': [], 'guard_box': [0, 0, 0]}
        t = X.data(0, r, plan, [], (0, 0, 0)); s.assertEqual(t.count('bw_kib_door("a", 750, 1, '), 2); s.assertNotIn('bw_kib_door("a", level.bw_kia_z', t)
        s.assertEqual(t.count('level.bw_m_mm = "tag_origin";'), 1)


if __name__ == '__main__':
    unittest.main()
