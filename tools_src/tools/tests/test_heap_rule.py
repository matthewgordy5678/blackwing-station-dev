"""The rule "shrunk to a heap" of map_port/convert.py (made by thread fb549564, 12-23): a long piece may be as large as it is far away."""
import json, os, sys, tempfile, unittest
import numpy as np
sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
from map_port import convert as C
BOX = [-5120, 4480, -1536, 3712, 5888, 1280]                                   # piece 7 of Point of Contact
MAP = [-6751, -5439, -171, 3949, 4845, 1704]


class Heap(unittest.TestCase):
    def run_it(self, at, radius=5212.4, tris=1000):
        w = tempfile.mkdtemp(prefix='heap_', dir=os.environ.get('BW_TMP')); fo = 'bw_own_town_07'
        def put(p, v): os.makedirs(os.path.dirname(p), exist_ok=True); json.dump(v, open(p, 'w'))
        put(C.own(w, 'zm_t', 'recipe.json'), {'box': MAP, 'pieces': [{'folder': fo, 'box': BOX, 'tris': 1000, 'in_map': 1000}], 'merged': {fo: 'bw_own_town_out'}})
        put(os.path.join(w, 'out/bw_own_town_out/bw_models.json'), {'models': [{'name': fo + '_01', 'radius': radius, 'tris': tris}]})
        if at is not None: os.makedirs(os.path.join(w, 'out/_light')); np.savez_compressed(os.path.join(w, 'out/_light', fo + '.npz'), at=at, e=at)
        return C.room_faults('zm_t', w)
    big = np.random.default_rng(1).uniform(BOX[:3], BOX[3:], (1000, 3)).astype('f4')
    def test_long_piece_passes(self): self.assertEqual(self.run_it(self.big), [])
    def test_shrunk_map_stops(self): self.assertIn('heap', self.run_it(self.big * .0254)[0])
    def test_whole_shrunk_map_stops(self): self.assertIn('heap', self.run_it(np.random.default_rng(2).uniform(MAP[:3], MAP[3:], (1000, 3)).astype('f4') * .0254)[0])
    def test_no_file_proves_nothing(self): self.assertIn('heap', self.run_it(None)[0])
    def test_file_of_another_build_proves_nothing(self): self.assertIn('heap', self.run_it(self.big[:900])[0])
    def test_broken_numbers_prove_nothing(self):
        a = self.big.copy(); a[0, 0] = np.nan; self.assertIn('heap', self.run_it(a)[0])
    def test_other_rules_stay(self): self.assertIn('triangles', self.run_it(self.big, 7000, 300)[0])


if __name__ == '__main__': unittest.main()
