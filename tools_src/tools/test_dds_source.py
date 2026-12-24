"""bake(): a texture that names its picture in an extension must not stop the build (Mayday: KeyError 'source'); the usual form gives the same picture as before."""
import importlib.util, os, sys, tempfile, unittest
from PIL import Image
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, 'C:/BO7 Kronos/blackwing_bo7_prototype/tools')
def load(p):
    s = importlib.util.spec_from_file_location('R' + str(abs(hash(p))), p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
NEW = load(os.environ.get('ROOM') or (H + '/bo3_map_room_to_ff.py')); OLD = load(H + '/bo3_map_room_to_ff.before.py' if os.path.exists(H + '/bo3_map_room_to_ff.before.py') else H + '/bo3_map_room_to_ff.py')
class M:
    def __init__(s, t, uri): s.j = {'images': [{'uri': uri}], 'textures': [t]}
    def img(s, r): return r if os.path.isfile(r) else None
g = {'name': 'a', 'pbrMetallicRoughness': {'baseColorTexture': {'index': 0}}}
class T(unittest.TestCase):
    def setUp(s): s.p = os.path.join(tempfile.mkdtemp(), 'x.png'); Image.new('RGB', (16, 16), (200, 40, 10)).save(s.p)
    def test_extension(s): s.assertEqual(NEW.bake(M({'extensions': {'MSFT_texture_dds': {'source': 0}}}, s.p), {}, g, 64).tobytes(), OLD.bake(M({'source': 0}, s.p), {}, g, 64).tobytes())
    def test_extension_no_file(s): s.assertIsNone(NEW.bake(M({'extensions': {'MSFT_texture_dds': {'source': 0}}}, 'nothing.dds'), {}, g, 64))
    def test_usual(s): s.assertEqual(NEW.bake(M({'source': 0}, s.p), {}, g, 64).tobytes(), OLD.bake(M({'source': 0}, s.p), {}, g, 64).tobytes())
if __name__ == '__main__': unittest.main()
