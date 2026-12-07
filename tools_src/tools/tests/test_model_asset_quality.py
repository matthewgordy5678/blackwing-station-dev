import tempfile, unittest, sys, struct
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parent))  # make_test_bundle lives next to this test (tools/tests)
from make_test_bundle import make_bundle
from loader_contract import build_asset_package
from asset_readiness import audit
class Quality(unittest.TestCase):
    def test_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(make_bundle(tmp))
            def check():
                files=[p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and p.name!='asset-package.json']
                build_asset_package(root,{'assets':[{'id':'model','kind':'model','files':files}]})
                return audit(root)
            self.assertTrue(check()['model_quality_passed'])
            next(root.rglob('*.png')).write_bytes(b'')
            self.assertFalse(check()['model_quality_passed'])
    def test_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/'model.bin').write_bytes(b'unknown')
            build_asset_package(root,{'assets':[{'id':'model','kind':'model','files':['model.bin']}]})
            self.assertEqual(audit(root)['model_quality'][0]['status'],'unverified_format')
