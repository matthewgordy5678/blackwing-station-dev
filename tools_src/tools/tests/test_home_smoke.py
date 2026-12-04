import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from home_smoke_test import check
from loader_contract import build_asset_package

class HomeSmoke(unittest.TestCase):
    def test_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p/'a.bin').write_bytes(b'fixture')
            build_asset_package(p, {'assets':[{'id':'mesh','kind':'model','files':['a.bin']}]})
            report = check(p)
            self.assertTrue(report['local_bridge_passed'])
            self.assertTrue(report['package_plan_available'])
            self.assertFalse(report['native_loading_tested'])
    def test_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = check(tmp)
            self.assertTrue(report['local_bridge_passed'])
            self.assertFalse(report['package_plan_available'])
