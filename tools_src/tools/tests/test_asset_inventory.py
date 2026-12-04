import unittest, tempfile, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from loader_contract import build_asset_package
from asset_readiness import audit
class InventoryTest(unittest.TestCase):
    def test_duplicate_and_shared(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            for n in ('a','b'): (p/n).write_bytes(b'123')
            build_asset_package(p,{'assets':[{'id':'tex','kind':'texture','files':['a']},{'id':'prop','kind':'prop','files':['a','b'],'dependencies':['tex']},{'id':'other','kind':'prop','files':['b'],'dependencies':['tex']}]})
            r=audit(p)['inventory']
            self.assertEqual(r['total_bytes'],6)
            self.assertEqual(r['potential_savings_bytes'],3)
            self.assertEqual(r['shared_dependencies'],{'tex':['other','prop']})
            self.assertEqual(r['shared_files']['a'],['prop','tex'])
            self.assertTrue((p/'b').exists())
    def test_unique_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); (p/'a').write_bytes(b'a'); (p/'b').write_bytes(b'b')
            build_asset_package(p,{'assets':[{'id':'tex','kind':'texture','files':['a','b']}]})
            self.assertEqual(audit(p)['inventory']['potential_savings_bytes'],0)
