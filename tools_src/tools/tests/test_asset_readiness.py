import unittest, tempfile, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from loader_contract import build_asset_package
from asset_readiness import audit
class TestReadiness(unittest.TestCase):
    def test_categories_and_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); (p/'fixture').write_bytes(b'test')
            assets=[{'id':k,'kind':k,'files':['fixture']} for k in ('model','skeleton','animation','material','texture','collision','navigation','audio')]
            assets += [{'id':'hero','kind':'character','files':['fixture'],'dependencies':['model','skeleton','animation','material','texture']}, {'id':'level','kind':'map','files':['fixture'],'dependencies':['hero','collision']}, {'id':'gun','kind':'weapon','files':['fixture'],'dependencies':['model']}]
            build_asset_package(p,{'assets':assets}); r=audit(p,{'features':['register_character']}); rows={a['id']:a for a in r['assets']}
            self.assertEqual(rows['hero']['missing_dependency_categories'],[])
            self.assertEqual(rows['level']['missing_dependency_categories'],['navigation'])
            self.assertIn('audio',rows['gun']['missing_dependency_categories'])
            self.assertTrue(rows['hero']['declared_runtime_capability']); self.assertFalse(r['runtime_ready'])
    def test_transitive_substitution(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); (p/'fixture').write_bytes(b'test')
            build_asset_package(p,{'assets':[
                {'id':'mesh','kind':'model','files':['fixture'],'fidelity':'stock_substitution'},
                {'id':'prop','kind':'prop','files':['fixture'],'dependencies':['mesh']},
                {'id':'map','kind':'map','files':['fixture'],'dependencies':['prop']}]})
            r=audit(p); rows={a['id']:a for a in r['assets']}
            self.assertEqual(rows['map']['stock_substitutions'],['mesh'])
            self.assertFalse(r['dependency_audit_passed'])
            self.assertFalse(r['runtime_ready'])
