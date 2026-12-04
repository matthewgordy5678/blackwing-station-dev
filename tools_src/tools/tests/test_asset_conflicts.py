import unittest,tempfile,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from loader_contract import build_asset_package
from asset_conflicts import compare
class ConflictTests(unittest.TestCase):
    def check(self, left, right):
        with tempfile.TemporaryDirectory() as tmp:
            roots=[Path(tmp)/n for n in ('a','b')]
            for root,(name,path,data) in zip(roots,(left,right)):
                root.mkdir(); (root/path).write_bytes(data)
                build_asset_package(root,{'assets':[{'id':name,'kind':'texture','files':[path]}]})
            return compare(*roots)
    def test_identical(self):
        r=self.check(('x','a',b'a'),('x','a',b'a'))
        self.assertFalse(r['portable_conflict_detected']); self.assertEqual(r['identical_declared_assets'],['x'])
    def test_changed(self):
        r=self.check(('x','a',b'a'),('x','a',b'b'))
        self.assertEqual(r['conflicting_asset_ids'],['x']); self.assertTrue(r['path_collisions'][0]['content_differs'])
    def test_case_collision(self):
        r=self.check(('x','A',b'a'),('y','a',b'a'))
        self.assertTrue(r['portable_conflict_detected']); self.assertFalse(r['path_collisions'][0]['content_differs'])
