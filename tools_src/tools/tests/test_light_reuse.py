"""The kept light of a piece is used again only when it was made from the same things (Ghosts mission 1, 2026-12-27: new sky, old light)."""
import os, sys, tempfile, unittest
from types import SimpleNamespace as NS
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
import bo3_map_room_to_ff as R, bo3_own_map as M


class Reuse(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.d = t.name
        self.glb, self.sky = self.put('m.glb', b'map one'), self.put('sky.png', b'sky one')
        self.put('m.materials.json', b'{}'); self.baked = {'rays': 32, 'sky': (self.sky, 1.0), 'gain': .2, 'sky_gain': 12, 'lift': 1.0}
        self.first = self.key()

    def put(self, n, b):
        p = os.path.join(self.d, n)
        with open(p, 'wb') as f: f.write(b)
        return p

    def key(self, lo=(0, 0, 0), hi=(9, 9, 9), **k):
        return R.light_key(self.glb, np.array(lo, float), np.array(hi, float), dict(self.baked, **k))

    def test_same_things_same_key(self): self.assertEqual(self.first, self.key())

    def test_sky_picture_by_content(self):
        self.assertEqual(self.first, self.key(sky=(self.put('copy.png', b'sky one'), 1.0)))      # another name, same picture
        self.put('sky.png', b'sky two longer'); self.assertNotEqual(self.first, self.key())     # same name, another picture

    def test_sky_colour_and_strength(self):
        self.assertNotEqual(self.first, self.key(sky=(self.sky, 2.0)))
        self.assertNotEqual(self.key(sky=(.5, .6, .7)), self.key(sky=(.5, .6, .8)))

    def test_rays(self): self.assertNotEqual(self.first, self.key(rays=16))

    def test_box(self): self.assertNotEqual(self.first, self.key(hi=(9, 9, 10)))

    def test_lamps_and_walls_are_in_the_map_file(self):
        self.put('m.glb', b'map with other lamps'); self.assertNotEqual(self.first, self.key())

    def test_materials(self):
        self.put('m.materials.json', b'{"a": 1}'); self.assertNotEqual(self.first, self.key())

    def test_piece_with_a_file_of_its_own_looks_at_the_light_file(self):
        a = self.key(light_glb=self.put('whole.glb', b'whole')); self.put('whole.glb', b'whole, new lamps')
        self.assertNotEqual(a, self.key(light_glb=os.path.join(self.d, 'whole.glb')))

    def test_strengths_put_on_afterwards_need_no_new_light(self):
        for k in (dict(gain=9), dict(sky_gain=1), dict(lift=.6)): self.assertEqual(self.first, self.key(**k))

    def test_file(self):
        p = os.path.join(self.d, 'l.npz'); a = np.ones((4, 3)); self.assertIsNone(R.kept_light(p, 'k'))
        np.savez_compressed(p, at=a, e=a); self.assertIsNone(R.kept_light(p, 'k'))              # old file: says nothing
        np.savez_compressed(p, at=a, e=a, key='k'); self.assertIsNotNone(R.kept_light(p, 'k')); self.assertIsNone(R.kept_light(p, 'other'))
        for b in (b'', b'broken', b'PK\x03\x04 cut'): self.put('l.npz', b); self.assertIsNone(R.kept_light(p, 'k'))

    def test_first_light_round_sees_an_old_sky(self):
        o = NS(map='m', out=self.d, gain=0, sky=12, lift=1.0); r = {'sky': {'picture': self.sky}}
        p = {'folder': 'bw_a', 'ring': 0, 'box': [0, 0, 0, 9, 9, 9]}; os.makedirs(self.d + '/_light')
        with mock.patch.object(M, 'glb_of', lambda m: self.glb):
            self.assertFalse(M.has_light(o, r, p))
            np.savez_compressed(self.d + '/_light/bw_a.npz', at=1, e=1, key=R.light_key(self.glb, [0] * 3, [9] * 3, M.bake_of(o, r, p)))
            self.assertTrue(M.has_light(o, r, p)); self.put('sky.png', b'sky two longer'); self.assertFalse(M.has_light(o, r, p))


if __name__ == '__main__': unittest.main()
