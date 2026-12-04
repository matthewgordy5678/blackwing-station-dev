"""Whole BO3 maps in pieces, characters on BO7's skeleton, lookup by name. No game, no linker, no GrayWolf needed."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bo3_character_to_ff as X
import bo3_fetch as F
import bo3_map_room_to_ff as R
import bo3_whole_map_to_ff as W
import cod_clipboard as CC


class Cut(unittest.TestCase):
    def test_every_cell_is_in_exactly_one_piece(self):
        rng = np.random.default_rng(3)
        c = np.unique(rng.integers(-40, 60, (4000, 3)), axis=0)
        n = rng.integers(1, 900, len(c))
        parts = W.split(c, n, 100000, 4096)
        self.assertEqual(sum(len(p[0]) for p in parts), len(c))
        self.assertEqual(sum(int(p[1].sum()) for p in parts), int(n.sum()))
        self.assertGreater(len(parts), 5)
        for a, k in parts:
            self.assertLessEqual(k.sum(), 100000)
            self.assertLessEqual((a.max(0) + 1 - a.min(0)).max() * W.CELL, 4096)
        for i, (a, _n) in enumerate(parts):                                   # boxes do not overlap
            for b, _m in parts[i + 1:]:
                self.assertTrue((np.minimum(a.max(0), b.max(0)) < np.maximum(a.min(0), b.min(0))).any())

    def test_one_very_dense_cell_does_not_loop(self):
        self.assertEqual(len(W.split(np.array([[0, 0, 0]]), np.array([10 ** 9]), 10, 64)), 1)

    def test_far_skyline_is_left_out(self):
        c = np.array([[0, 0, 0], [5, 0, 0], [500, 0, 0]])
        self.assertEqual(W.near(c, np.array([[10., 10, 10]]), 1400).tolist(), [True, True, False])
        self.assertTrue(W.near(c, np.zeros((0, 3)), 1400).all())

    def test_used_points(self):
        e = [{'origin': '1 2 3', 'targetname': 'zombie_door'}, {'origin': '9 9 9', 'classname': 'fx'}, {'origin': 'x', 'targetname': 'zombie_door'}, {'targetname': 'zombie_door'}]
        self.assertEqual(W.used_points(e).tolist(), [[1, 2, 3]])
        self.assertEqual(W.used_points([]).shape, (0, 3))

    def test_script_has_no_literal_zero(self):
        p = {'map': 'm', 'origin': [10, -10, 0], 'pieces': [{'folder': 'a', 'box': [0, 0, 0, 20, 20, 0]}, {'folder': 'b', 'box': [-900, 0, 0, -800, 20, 64]}]}
        s = W.script(p, {'a': ['a_01'], 'b': ['b_01', 'b_02']})
        self.assertEqual(s.count('bw_wm_add("'), 3)
        self.assertNotRegex(s, r'[(, ]0[,);]')
        self.assertNotRegex(s, r'[(,] -\d')

    def test_thin_keeps_the_shape(self):
        g = np.arange(41) * 0.5
        v = np.array([[x, y, 0.] for x in g for y in g])
        i = np.arange(40 * 41).reshape(40, 41)[:, :40].ravel()
        t = np.concatenate([np.stack([i, i + 1, i + 41], 1), np.stack([i + 1, i + 42, i + 41], 1)])
        n, uv = np.tile([0, 0, 1.], (len(v), 1)), v[:, :2] / 400
        q = R.thin(v, n, uv, t, 2)
        self.assertLess(len(q), len(t) / 8)
        self.assertGreater(len(q), 50)
        self.assertGreaterEqual(np.ptp(v[np.unique(q)], axis=0)[:2].min(), 18)


def bone(n, p, at):
    M = np.eye(4); M[:3, 3] = at
    return [n, p, np.array(at, float), None, None, M]


class Characters(unittest.TestCase):
    def setUp(self):
        self.bo3 = [bone('tag_origin', -1, [0, 0, 0]), bone('j_mainroot', 0, [0, 0, 94]), bone('j_shoulder_le', 1, [0, 20, 140]), bone('j_elbow_le', 2, [0, 48, 140]),
                    bone('j_elbow_bulge_le', 3, [0, 48, 138])]
        self.bo7 = [{'name': 'tag_origin', 'parent': -1, 'wp': [0, 0, 0]}, {'name': 'j_mainroot', 'parent': 0, 'wp': [0, 0, 97]},
                    {'name': 'j_shoulder_le', 'parent': 1, 'wp': [0, 20, 146]}, {'name': 'j_elbow_le', 'parent': 2, 'wp': [0, 20, 118]}]

    def test_arm_turns_to_the_bo7_stand(self):
        rt = X.retarget(self.bo3, self.bo7)
        _i, T, m = rt[2]
        np.testing.assert_allclose(T @ np.array([0, 20., 140]) + m, [0, 20, 146], atol=1e-6)
        np.testing.assert_allclose(T @ np.array([0, 48., 140]) + m, [0, 20, 118], atol=1e-6)

    def test_unknown_bone_hangs_on_its_parent(self):
        self.assertEqual(X.retarget(self.bo3, self.bo7)[4][0], 3)

    def test_weights_stay_whole_and_at_most_four(self):
        rt = X.retarget(self.bo3, self.bo7)
        m = {'vp': np.array([[0, 30., 140]]), 'vn': np.array([[1., 0, 0]]), 'mi': np.array([5]), 'wb': np.arange(5), 'wv': np.array([.1, .2, .3, .2, .2])}
        _p, n, b, w = X.bind(m, rt)
        self.assertEqual(b.shape, (1, 4)); self.assertAlmostEqual(w.sum(), 1); self.assertAlmostEqual(np.linalg.norm(n), 1, 5)
        self.assertAlmostEqual(w[0][b[0] == 3].sum(), .4)

    def test_head_is_turned_onto_the_body(self):
        a = np.eye(4); a[:3, :3] = [[0, 0, 1], [0, 1, 0], [-1, 0, 0]]; a[:3, 3] = [0, 0, 140]
        body = [['j_spine4', -1, a[:3, 3], None, None, a]]
        h = np.eye(4); h[:3, 3] = [10, 0, 0]
        head = [['j_spine4', -1, np.zeros(3), None, None, np.eye(4)], ['j_head', 0, h[:3, 3], None, None, h]]
        m = [{'vp': np.array([[10., 0, 0]]), 'vn': np.array([[1., 0, 0]])}]
        X.put_on(body, head, m)
        np.testing.assert_allclose(m[0]['vp'], [[0, 0, 130]], atol=1e-6)
        np.testing.assert_allclose(head[1][2], [0, 0, 130], atol=1e-6)
        with self.assertRaises(X.C.BadInput):
            X.put_on(body, [['other', -1, np.zeros(3), None, None, np.eye(4)]], m)


class ByName(unittest.TestCase):
    def src(self, models):
        s = F.Source.__new__(F.Source)
        s.out = tempfile.mkdtemp(); s.calls = []
        s.call = lambda tool, **a: {'items': [{'name': n, 'zone': z} for n, z in models if n in a.get('names', [n]) and all(c in n for c in a.get('contains', []))]}
        s.model = lambda n: 'DIR/' + n
        return s

    def test_body_gets_its_head_and_own_zone_first(self):
        s = self.src([('c_x_body1', 'usermaps\\a.ff'), ('c_x_body1', 'zone\\b.ff'), ('c_x_head1', 'zone\\b.ff'), ('c_x_body1_g_legs', 'zone\\b.ff')])
        self.assertEqual(s.get('character', 'c_x_body1'), ['DIR/c_x_body1', 'DIR/c_x_head1'])
        self.assertEqual(s.get('character', 'c_a_fb'), ['DIR/c_a_fb'])
        self.assertEqual(s.zones(['c_x_body1']), {'c_x_body1': 'zone\\b.ff'})
        self.assertEqual(s.find('character', 'X'), ['c_x_body1', 'c_x_head1'])

    def test_clipboard_takes_names_only_when_asked(self):
        i = {'kind': 'character', 'from': 'bo3', 'path': '', 'name': 'c_x_fb', 'meta': {}}
        self.assertIsNone(CC._bo3_real_source(i, 'bo7'))
        self.assertEqual(CC._bo3_real_source(dict(i, meta={'fetch': True}), 'bo7'), 'name')
        self.assertIsNone(CC._bo3_real_source(dict(i, meta={'fetch': True}), 'waw'))

    def test_paste_by_name_builds_and_does_not_install(self):
        s = mock.Mock(); s.get.return_value = ['B', 'H']
        with mock.patch.object(F, 'Source', return_value=s), mock.patch.object(X, 'build', return_value='MOD') as b:
            r = CC._paste_real_bo3({'kind': 'character', 'from': 'bo3', 'path': '', 'name': 'c_x_body1', 'meta': {'fetch': True}}, 'name', Path('O'), log=lambda *_: None)
        self.assertEqual(b.call_args[0][0], ['B', 'H']); s.close.assert_called_once()
        self.assertIn('Not installed', r['details']['limits'])


if __name__ == '__main__':
    unittest.main()
