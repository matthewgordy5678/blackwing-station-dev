"""test_few_places.py [folder of bo3_map_light.py]: a room with fewer places than colours gets a palette; a normal room gets exactly the palette of before."""
import importlib.util, os, sys, unittest
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); T = 'C:/BO7 Kronos/blackwing_bo7_prototype/tools'; sys.path.insert(0, T)
def load(p):
    s = importlib.util.spec_from_file_location('L' + str(abs(hash(p))), p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
NEW = load(os.environ.get('LIGHT') or (H + '/bo3_map_light.py' if os.path.exists(H + '/bo3_map_light.before.py') else T + '/bo3_map_light.py'))
def pal(m, n):
    cls = next(v for v in vars(m).values() if isinstance(v, type) and hasattr(v, 'palette')); o = cls.__new__(cls); o.rng = np.random.default_rng(5); r = np.random.default_rng(1)
    return o.palette(r.random((n, 3)), r.random(n) + .1, 32)
class T1(unittest.TestCase):
    def test_few(s):
        for n in (1, 7, 31): c = pal(NEW, n); s.assertEqual(c.shape, (32, 3)); s.assertTrue(np.isfinite(c).all())
    def test_same_as_before(s):
        old = H + '/bo3_map_light.before.py'
        if os.path.exists(old): s.assertTrue(all(np.array_equal(pal(NEW, n), pal(load(old), n)) for n in (32, 500, 5000)))
if __name__ == '__main__': unittest.main()
