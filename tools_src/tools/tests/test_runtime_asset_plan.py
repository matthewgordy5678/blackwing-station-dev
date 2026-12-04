import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from loader_contract import build_asset_package
from runtime_plan import build_plan

class RuntimePlanTests(unittest.TestCase):
    def test_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp); (p/'a.bin').write_bytes(b'fixture')
            build_asset_package(p, {'assets': [{'id':'map','kind':'map','files':['a.bin'],'dependencies':['mesh']}, {'id':'mesh','kind':'model','files':['a.bin']}]})
            plan = build_plan(p)
            self.assertEqual([s['id'] for s in plan['steps']], ['mesh','map'])
            self.assertEqual(plan['map_candidates'], ['map'])
            self.assertFalse(plan['executable']); self.assertFalse(plan['runtime_ready'])
            self.assertTrue(any(b['reason']=='no_verified_runtime_interface' for b in plan['blockers']))
            (p/'a.bin').write_bytes(b'tampered')
            with self.assertRaises(ValueError): build_plan(p)

    def test_verify_plan(self):
        from runtime_plan import verify_plan
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp); (p/'a.bin').write_bytes(b'fixture')
            spec = {'assets': [{'id':'mesh','kind':'model','files':['a.bin']}]}
            build_asset_package(p, spec)
            plan = build_plan(p)
            self.assertEqual(verify_plan(p, plan)['status'], 'verified_offline_only')
            edited = dict(plan, executable=True)
            with self.assertRaises(ValueError): verify_plan(p, edited)
            (p/'a.bin').write_bytes(b'new fixture')
            build_asset_package(p, spec)
            with self.assertRaises(ValueError): verify_plan(p, plan)
