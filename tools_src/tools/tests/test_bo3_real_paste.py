"""Original BO3 pieces -> BO7 model zone: source detection, material baking, holes, welding. No linker and no game needed."""
import os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
import numpy as np
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bo3_map_room_to_ff as R
import cod_clipboard as CC


class FakeMap:
    def __init__(self, d): self.d, self.j = d, {'images': [], 'textures': []}
    def img(self, rel):
        p = os.path.join(self.d, rel)
        return p if os.path.isfile(p) else None


class Paste(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.d = self.t.name
    def tearDown(self): self.t.cleanup()
    def png(self, n, c, size=(32, 32)):
        Image.new('RGBA', size, c).save(os.path.join(self.d, n)); return {'path': n}

    def test_source(self):
        item = {'kind': 'weapon', 'from': 'bo3', 'path': self.d, 'name': 'x'}
        self.assertIsNone(CC._bo3_real_source(item, 'bo7'))
        Path(self.d, 'a_LOD0.cast').write_bytes(b'')
        self.assertEqual(CC._bo3_real_source(item, 'bo7'), 'model')
        self.assertIsNone(CC._bo3_real_source(item, 'waw'))
        self.assertIsNone(CC._bo3_real_source(dict(item, **{'from': 'bo1'}), 'bo7'))
        Path(self.d, 'm.glb').write_bytes(b'')
        m = {'kind': 'map', 'from': 'bo3', 'path': os.path.join(self.d, 'm.glb'), 'name': 'm'}
        self.assertEqual(CC._bo3_real_source(m, 'bo7'), 'whole_map')          # since 12-04: cut into pieces
        self.assertEqual(CC._bo3_real_source(dict(m, meta={'box': [0] * 6, 'origin': [0] * 3}), 'bo7'), 'room')

    def test_paste_never_installs_and_tells_limits(self):
        import bo3_gun_to_ff as B
        with mock.patch.object(B, 'build', return_value='MOD') as b:
            r = CC._paste_real_bo3({'kind': 'weapon', 'from': 'bo3', 'path': self.d, 'name': 'Thunder Gun!', 'meta': {}}, 'model', Path(self.d), log=lambda *_: None)
        self.assertEqual(b.call_args[0][1], 'bw_thunder_gun')
        self.assertIn('no collision', r['details']['limits']); self.assertIn('Not installed', r['details']['limits'])

    def test_layers_tint_and_mask(self):
        w = self.png('w.png', (255, 255, 255, 255)); half = Image.new('RGBA', (32, 32), (0, 0, 0, 255)); half.paste((255, 0, 0, 255), (16, 0, 32, 32)); half.save(os.path.join(self.d, 'm.png'))
        m = {'layers': [{'albedo': w, 'tint': [1, 0, 0], 'uv_scale': [4, 4]}, {'albedo': w, 'tint': [0, 1, 0], 'uv_scale': [1, 1], 'mask': {'path': 'm.png', 'channel': 'r'}}]}
        a = np.asarray(R.bake(FakeMap(self.d), m, {'name': 'x'}, 64))
        self.assertGreater(a[8, 2, 0], 250); self.assertLess(a[8, 2, 1], 5)
        self.assertGreater(a[8, 30, 1], 250); self.assertLess(a[8, 30, 0], 5)

    def test_holes_are_filled(self):
        im = Image.new('RGBA', (32, 32), (200, 0, 0, 255)); im.paste((0, 0, 0, 0), (0, 24, 32, 32)); im.save(os.path.join(self.d, 'c.png'))
        m = {'alpha': 'cutout', 'albedo': {'path': 'c.png'}}
        self.assertAlmostEqual(R.holes(FakeMap(self.d), m)[0], 0.75)
        mp = FakeMap(self.d); mp.mats = {'cloth': dict(m, name='cloth')}
        R.material(mp, {'name': 'cloth'}, 'keep', self.d, 64)                 # since batch6 the holes stay as they are ...
        self.assertEqual(np.asarray(Image.open(os.path.join(self.d, 'keep_col.png')).convert('RGBA'))[30, 16, 3], 0)
        with mock.patch.dict(os.environ, BW_MAP_HOLE_FILL='1'):                # ... and are filled only when asked for
            R.material(mp, {'name': 'cloth'}, 'o', self.d, 64)
        a = np.asarray(Image.open(os.path.join(self.d, 'o_col.png')).convert('RGB'))
        self.assertGreater(a[30, 16, 0], 150)                    # the hole has the cloth's colour, not black
        self.assertEqual(R.holes(mp, {'alpha': 'auto', 'albedo': {'path': 'c.png'}, 'color_tint': {'mask': {'channel': 'a'}}}), (1.0, None))

    def test_weld_brings_uv_near_zero(self):
        p = np.zeros((4, 3)); uv = np.array([[40, 40], [41, 40], [41, 41], [40, 41.]]); t = np.array([[0, 1, 2], [0, 2, 3]])
        _p, _n, u, f = R.weld(p, p, uv, t)
        self.assertLessEqual(np.abs(u).max(), 1); self.assertEqual(len(u), 4); self.assertEqual(f.shape, (2, 3))


if __name__ == '__main__': unittest.main()
