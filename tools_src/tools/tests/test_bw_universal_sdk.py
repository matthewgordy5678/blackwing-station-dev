import json, tempfile, unittest, zipfile
from unittest.mock import patch
from pathlib import Path
import sys
TOOLS=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(TOOLS))
import bw_target, bw_compat, bw_batch_convert

class UniversalSDKTests(unittest.TestCase):
 def test_targets_retain_existing_contract(self):
  self.assertEqual(bw_target.validate_target('BO3').name,'bo3')
  self.assertEqual(bw_target.validate_target('bo7').name,'bo7')
  with self.assertRaises(ValueError): bw_target.validate_target('bo8')
 def test_detect_formats(self):
  self.assertEqual(bw_compat.detect_asset('a.map')['kind'],'map_source')
  self.assertEqual(bw_compat.detect_asset('a.xmodel_export')['kind'],'model')
  self.assertEqual(bw_compat.detect_asset('a.navmesh')['kind'],'navigation')
 def test_auto_asset_roots_never_scans_a_volume_root(self):
  with tempfile.TemporaryDirectory() as td, patch.dict('os.environ', {'BW_BO3_ASSET_ROOT': str(Path(td).anchor)}), patch('bw_paths.get', return_value=None):
   roots=bw_compat.auto_asset_roots(td)
   self.assertTrue(all(Path(root) != Path(Path(root).anchor) for root in roots))
 def test_project_discovery_refuses_volume_root(self):
  with self.assertRaisesRegex(ValueError, 'filesystem root'):
   bw_compat.discover_project(Path.cwd().anchor)
 def test_batch_output_must_be_outside_source(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td)/'project'; root.mkdir()
   with self.assertRaisesRegex(ValueError, 'outside the original map project'):
    bw_batch_convert.convert_project(root,root/'generated')
 def test_selector_registration_is_additive_and_never_playable(self):
  station=bw_compat.selector_registration(Path('C:/sources/blackwing_station'),['room_a.map','room_b.map'])
  self.assertEqual(station['name'],'Blackwing Station')
  self.assertEqual(station['menu_styles'],['BO1 Classic','Blackwing Galaxy'])
  self.assertEqual(station['world'],'Galaxy')
  self.assertTrue(station['session_options']['solo'])
  self.assertTrue(station['session_options']['private_coop'])
  self.assertTrue(station['preserves_official_maps'])
  self.assertFalse(station['in_game_menu_visible'])
  self.assertFalse(station['playable'])
  self.assertFalse(station['native_loading_verified'])
  mustafar=bw_compat.selector_registration(Path('C:/sources/mustafar'))
  self.assertEqual(mustafar['name'],'Mustafar')
  self.assertFalse(mustafar['host_map_mode']['launch_api_verified'])
 def test_batch_package_and_incremental(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td)/'src'; root.mkdir(); out=Path(td)/'out'; out.mkdir()
   mp=root/'tiny.map'; mp.write_text('''iwmap 4\n{\"classname\" \"worldspawn\"\n}{\n( 0 0 0 ) ( 0 1 0 ) ( 1 1 0 ) test 0 0 0 1 1\n( 0 0 1 ) ( 1 0 1 ) ( 1 1 1 ) test 0 0 0 1 1\n( 0 0 0 ) ( 1 0 0 ) ( 1 0 1 ) test 0 0 0 1 1\n( 0 1 0 ) ( 0 1 1 ) ( 1 1 1 ) test 0 0 0 1 1\n( 0 0 0 ) ( 0 0 1 ) ( 0 1 1 ) test 0 0 0 1 1\n( 1 0 0 ) ( 1 1 0 ) ( 1 1 1 ) test 0 0 0 1 1\n}\n''',encoding='utf-8')
   first=bw_batch_convert.convert_project(root,out)
   self.assertEqual(first['maps'][0]['status'],'converted')
   self.assertFalse(first['maps'][0]['playable'])
   self.assertEqual(first['selector_registration']['name'],'Tiny')
   self.assertFalse(first['selector_registration']['playable'])
   with zipfile.ZipFile(out/'tiny.bwmap.zip') as z: self.assertEqual(z.testzip(),None)
   second=bw_batch_convert.convert_project(root,out)
   self.assertEqual(second['maps'][0]['status'],'unchanged')
   row=second['maps'][0]
   self.assertEqual(row['package_integrity'],'verified_archive_hash_and_source_manifest')
   self.assertEqual(row['package_sha256'],bw_batch_convert._hash(out/'tiny.bwmap.zip'))
 def test_corrupt_cached_package_is_rebuilt_before_reuse(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td)/'src'; root.mkdir(); out=Path(td)/'out'; out.mkdir()
   mp=root/'tiny.map'; mp.write_text('iwmap 4\n{"classname" "worldspawn"\n}\n',encoding='utf-8')
   first=bw_batch_convert.convert_project(root,out)
   target=out/'tiny.bwmap.zip'
   self.assertEqual(first['maps'][0]['status'],'converted')
   target.write_bytes(b'partial zip from an interrupted copy')
   recovered=bw_batch_convert.convert_project(root,out)
   self.assertEqual(recovered['maps'][0]['status'],'converted')
   self.assertEqual(recovered['maps'][0]['package_integrity'],'verified_archive_hash_and_source_manifest')
   with zipfile.ZipFile(target) as archive:
    manifest=json.loads(archive.read('map_intermediate.json'))
    self.assertEqual(manifest['map']['source_sha256'],bw_batch_convert._hash(mp))
 def test_legacy_cache_without_package_digest_is_rebuilt(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td)/'src'; root.mkdir(); out=Path(td)/'out'; out.mkdir()
   mp=root/'tiny.map'; mp.write_text('iwmap 4\n{"classname" "worldspawn"\n}\n',encoding='utf-8')
   bw_batch_convert.convert_project(root,out)
   manifest_path=out/'batch_manifest.json'
   manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
   manifest['maps'][0].pop('package_sha256',None)
   manifest_path.write_text(json.dumps(manifest),encoding='utf-8')
   rebuilt=bw_batch_convert.convert_project(root,out)
   self.assertEqual(rebuilt['maps'][0]['status'],'converted')
   self.assertTrue(rebuilt['maps'][0]['package_sha256'])
 def test_source_and_dependency_changes_invalidate_package_cache(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td)/'src'; root.mkdir(); out=Path(td)/'out'; out.mkdir()
   mp=root/'tiny.map'
   mp.write_text('''iwmap 4\n// entity 0\n{\n"classname" "worldspawn"\n// brush 0\n{\n( 0 0 0 ) ( 0 1 0 ) ( 1 1 0 ) test 0 0 0 1 1\n( 0 0 1 ) ( 1 0 1 ) ( 1 1 1 ) test 0 0 0 1 1\n( 0 0 0 ) ( 1 0 0 ) ( 1 0 1 ) test 0 0 0 1 1\n( 0 1 0 ) ( 0 1 1 ) ( 1 1 1 ) test 0 0 0 1 1\n( 0 0 0 ) ( 0 0 1 ) ( 0 1 1 ) test 0 0 0 1 1\n( 1 0 0 ) ( 1 1 0 ) ( 1 1 1 ) test 0 0 0 1 1\n}\n}\n''',encoding='utf-8')
   texture=root/'test.png'; texture.write_bytes(b'original texture bytes')
   first=bw_batch_convert.convert_project(root,out)
   cached=bw_batch_convert.convert_project(root,out)
   self.assertEqual(first['maps'][0]['status'],'converted')
   self.assertEqual(cached['maps'][0]['status'],'unchanged')
   mp.write_text(mp.read_text(encoding='utf-8')+'// source changed\n',encoding='utf-8')
   source_changed=bw_batch_convert.convert_project(root,out)
   self.assertEqual(source_changed['maps'][0]['status'],'converted')
   texture.write_bytes(b'updated texture bytes with different length')
   dependency_changed=bw_batch_convert.convert_project(root,out)
   self.assertEqual(dependency_changed['maps'][0]['status'],'converted')
   with zipfile.ZipFile(out/'tiny.bwmap.zip') as archive:
    manifest=json.loads(archive.read('map_intermediate.json'))
    self.assertEqual(manifest['map']['source_sha256'],bw_batch_convert._hash(mp))
 def test_script_is_preserved_not_falsely_translated(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'x.gsc'; p.write_text('main() {}')
   row=bw_compat.translate_script_report(p)
   self.assertFalse(row['translated']); self.assertTrue(row['preserved_source'])
 def test_gsc_catalog_flags_unknown_calls(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'x.gsc'; p.write_text('main() { level.start_custom_round(); self.play_sound(); }')
   row=bw_compat.scan_gsc_functions(p)
   self.assertFalse(row['translated'])
   self.assertGreaterEqual(row['unsupported_count'],2)
 def test_cancel_and_failed_map_recovery(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td)/'src'; root.mkdir(); out=Path(td)/'out'; out.mkdir()
   mp=root/'tiny.map'; mp.write_text('iwmap 4\n{\"classname\" \"worldspawn\"\n}\n')
   cancelled=bw_batch_convert.convert_project(root,out,cancel=lambda:True)
   self.assertEqual(cancelled['maps'][0]['status'],'cancelled')
   with patch('bw_batch_convert.intermediate.build_package',side_effect=RuntimeError('fixture failure')):
    failed=bw_batch_convert.convert_project(root,out)
   self.assertEqual(failed['maps'][0]['status'],'failed')
   recovered=bw_batch_convert.convert_project(root,out)
   self.assertEqual(recovered['maps'][0]['status'],'converted')

if __name__=='__main__': unittest.main()
