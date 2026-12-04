import hashlib, json, tempfile, unittest, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from loader_contract import validate_asset_package

class TestAssetPackage(unittest.TestCase):
    def test_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp); (p/'source.bin').write_bytes(b'fixture')
            f = {'path':'source.bin','bytes':7,'sha256':hashlib.sha256(b'fixture').hexdigest()}
            assets = [{'id':'rig','kind':'skeleton','files':[f]}, {'id':'hero','kind':'character','files':[f],'dependencies':['rig']}]
            def check():
                (p/'asset-package.json').write_text(json.dumps({'schema':'blackwing_asset_package/1','assets':assets}))
                return validate_asset_package(p)
            self.assertEqual(check()['registration_order'], ['rig','hero'])
            self.assertFalse(check()['runtime_ready'])
            assets[0]['dependencies']=['hero']
            with self.assertRaises(ValueError): check()
            assets[0]['dependencies']=[]
            assets[1]['dependencies']=['missing']
            with self.assertRaises(ValueError): check()
            assets[1]['dependencies']=['rig']; f['path']='../source.bin'
            with self.assertRaises(ValueError): check()
            f['path']='source.bin'; (p/'source.bin').write_bytes(b'changed')
            with self.assertRaises(ValueError): check()

    def test_builder(self):
        from loader_contract import build_asset_package
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p/'mesh.glb').write_bytes(b'fixture mesh')
            (p/'skin.png').write_bytes(b'fixture skin')
            spec = {'assets': [
                {'id':'hero','kind':'character','files':['mesh.glb'],'dependencies':['skin']},
                {'id':'skin','kind':'texture','files':['skin.png']},
                {'id':'weapon','kind':'weapon','files':['mesh.glb']},
                {'id':'map','kind':'map','files':['mesh.glb'],'dependencies':['hero','weapon']}]}
            report = build_asset_package(p, spec)
            self.assertEqual(report, validate_asset_package(p))
            self.assertLess(report['registration_order'].index('hero'), report['registration_order'].index('map'))
            old = (p/'asset-package.json').read_bytes()
            spec['assets'][0]['dependencies'] = ['missing']
            with self.assertRaises(ValueError): build_asset_package(p, spec)
            self.assertEqual(old, (p/'asset-package.json').read_bytes())
            spec['assets'][0]['files'] = ['../mesh.glb']
            with self.assertRaises(ValueError): build_asset_package(p, spec)

    def test_port_adapter(self):
        from loader_contract import package_port_export
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p/'weapon.gsc').write_text('fixture')
            (p/'port_report.json').write_text('{}')
            manifest = {'format':'blackwing_asset_manifest','version':1,'kind':'weapon','outputs':[{'file':'weapon.gsc'}], 'local_only':True,'publish':'block'}
            (p/'asset_manifest.json').write_text(json.dumps(manifest))
            result = package_port_export(p, {'result':'mapped','target_mode':'script'})
            self.assertEqual(result['fidelity'], 'stock_substitution')
            self.assertFalse(result['runtime_ready'])
            self.assertFalse(result['original_asset_verified'])
            self.assertEqual(validate_asset_package(p)['asset_count'],1)
            manifest['outputs'][0]['file']='../outside'
            (p/'asset_manifest.json').write_text(json.dumps(manifest))
            with self.assertRaises(ValueError): package_port_export(p, {})
