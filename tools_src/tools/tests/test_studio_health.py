import json, tempfile, unittest
from pathlib import Path
from tools.studio_health import inspect
class HealthTests(unittest.TestCase):
    def test_missing_and_syntax(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); reg=root/'tools'/'registry'; reg.mkdir(parents=True)
            (reg/'a.json').write_text(json.dumps({'id':'a','script':'tools/missing.pyw'})); (reg.parent/'bad.py').write_text('def broken(')
            r=inspect(root); self.assertEqual(r['registry_entries'],1); self.assertEqual(len(r['syntax_errors']),1); self.assertTrue(r['entries'][0]['issues']); self.assertFalse(r['native_runtime_verified'])
    def test_data_descriptions(self):
        from tools.studio_health import missing_data
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'data'/'maps').mkdir(parents=True); (root/'data'/'a.json').write_text('{}')
            self.assertEqual(missing_data(root,'data\\a.json'),[])
            self.assertEqual(missing_data(root,'data\\maps\\<key>.json (read) -> <key>_x.json (copy)'),[])
            self.assertEqual(missing_data(root,'data\\a.json, data\\maps\\<map key>.json (plans)'),[])
            self.assertEqual(missing_data(root,'data\\a.json, data\\gone.json'),['data\\gone.json'])
            self.assertEqual(missing_data(root,'data\\nofolder\\<key>.json'),['data\\nofolder\\<key>.json'])
    def test_helpers_relative(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); reg=root/'tools'/'registry'; reg.mkdir(parents=True); (reg.parent/'a.py').write_text('pass')
            (reg/'a.json').write_text(json.dumps({'id':'a','helpers':['a.py','tools\\a.py']})); self.assertEqual(inspect(root)['entries'][0]['issues'],[])

    def test_upgrade_tracker_is_in_health_report_and_unknowns_stay_explicit(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); reg=root/'tools'/'registry'; reg.mkdir(parents=True)
            (reg/'a.json').write_text(json.dumps({'id':'a','name':'Tool A','script':'tools/a.pyw'}),encoding='utf-8')
            (root/'tools'/'a.pyw').write_text('pass\n',encoding='utf-8')
            report=inspect(root)
            tracker=report['upgrade_tracking']
            self.assertEqual(tracker['registered_tool_count'],1)
            row=next(item for item in tracker['entries'] if item['tool_id']=='a')
            self.assertEqual(row['current_version'],'unversioned')
            self.assertEqual(row['regression_test_results']['status'],'not_recorded')
            self.assertEqual(row['exe_build_status'],'not_applicable')
            self.assertEqual(row['delivery_channels']['browser_app'],'not_implemented')
            self.assertEqual(row['delivery_channels']['local_lan_access'],'not_implemented')
            self.assertEqual(row['delivery_channels']['cloud_project_sync'],'not_implemented')
            self.assertEqual(row['delivery_channels']['user_accounts'],'not_implemented')
            self.assertFalse(tracker['native_bo7_runtime_verified'])

    def test_online_delivery_channels_remain_unverified_until_evidence_is_recorded(self):
        from tools.tool_upgrade_tracker import scan
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); reg=root/'tools'/'registry'; reg.mkdir(parents=True)
            (root/'tools'/'a.pyw').write_text('pass\n',encoding='utf-8')
            (reg/'a.json').write_text(json.dumps({'id':'a','name':'Tool A','script':'tools/a.pyw',
                'exe_name':'Tool A','cod_targets':['bo7']}),encoding='utf-8')
            tracking=root/'data'/'tool_upgrade_tracking.json'; tracking.parent.mkdir(parents=True)
            tracking.write_text(json.dumps({'tools':{'a':{'delivery_channels':{
                'browser_app':'implemented_local_only','cloud_project_sync':'drive_package_sync_verified'}}}}),encoding='utf-8')
            report=scan(root,local_exe_dir=root/'exe',drive_exe_dir=root/'drive-exe',drive_source_dir=root/'drive-source')
            row=next(item for item in report['entries'] if item['tool_id']=='a')
            self.assertEqual(row['delivery_channels']['browser_app'],'implemented_local_only')
            self.assertEqual(row['delivery_channels']['cloud_project_sync'],'drive_package_sync_verified')
            self.assertEqual(report['online_delivery_summary']['browser_app'],0)
            self.assertEqual(row['delivery_channels']['live_bo7_runtime'],'unverified')

    def test_upgrade_tracker_reports_gui_integration_and_packaged_gui_smoke(self):
        from tools.tool_upgrade_tracker import scan
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); reg=root/'tools'/'registry'; reg.mkdir(parents=True)
            (root/'tools'/'a.pyw').write_text('pass\n',encoding='utf-8')
            (reg/'a.json').write_text(json.dumps({'id':'a','name':'Tool A','script':'tools/a.pyw'}),encoding='utf-8')
            tracking=root/'data'/'tool_upgrade_tracking.json'; tracking.parent.mkdir(parents=True)
            tracking.write_text(json.dumps({'tools':{'a':{
                'gui_integration_status':'Room graph totals shown in the existing map preview.',
                'last_packaged_gui_smoke':{'status':'passed','at':'2026-12-03','summary':'Window opened.','window_title':'Tool A'},
                'new_improvements':['Shared room connectivity.'],'pending_integrations':['Exercise controls.']
            }}}),encoding='utf-8')
            report=scan(root,local_exe_dir=root/'exe',drive_exe_dir=root/'drive-exe',drive_source_dir=root/'drive-source')
            row=next(item for item in report['entries'] if item['tool_id']=='a')
            self.assertEqual(row['gui_integration_status'],'Room graph totals shown in the existing map preview.')
            self.assertEqual(row['packaged_gui_smoke_test']['status'],'passed')
            self.assertEqual(row['packaged_gui_smoke_test']['window_title'],'Tool A')
            self.assertEqual(row['pending_integrations'],['Exercise controls.'])
            self.assertEqual(report['upgrade_summary']['tools_with_recorded_improvements'],1)
            self.assertEqual(report['upgrade_summary']['tools_with_passed_packaged_gui_smoke'],1)

    def test_upgrade_tracker_counts_distinct_exes_and_exposes_duplicate_registry_entries(self):
        from tools.tool_upgrade_tracker import scan
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); reg=root/'tools'/'registry'; reg.mkdir(parents=True)
            (root/'tools'/'a.pyw').write_text('pass\n',encoding='utf-8')
            (root/'tools'/'b.pyw').write_text('pass\n',encoding='utf-8')
            (reg/'a.json').write_text(json.dumps({'id':'a','name':'Tool A','script':'tools/a.pyw','exe_name':'Shared App'}),encoding='utf-8')
            (reg/'b.json').write_text(json.dumps({'id':'b','name':'Tool B','script':'tools/b.pyw','exe_name':'Shared App'}),encoding='utf-8')
            exe=root/'exe'; exe.mkdir(); (exe/'Shared App.exe').write_bytes(b'packaged app')
            report=scan(root,local_exe_dir=exe,drive_exe_dir=root/'drive-exe',drive_source_dir=root/'drive-source')
            self.assertEqual(report['exe_expected_count'],1)
            self.assertEqual(report['exe_registry_entry_count'],2)
            self.assertEqual(report['exe_local_present_count'],1)
            self.assertEqual(report['duplicate_exe_registrations'],{'shared app.exe':['a','b']})

    def test_upgrade_tracker_detects_stale_source_and_records_test_evidence(self):
        import os
        from tools.tool_upgrade_tracker import record_test, scan
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); reg=root/'tools'/'registry'; reg.mkdir(parents=True)
            source=root/'tools'/'a.pyw'; source.write_text('pass\n',encoding='utf-8')
            (reg/'a.json').write_text(json.dumps({'id':'a','name':'Tool A','script':'tools/a.pyw','exe_name':'Tool A'}),encoding='utf-8')
            exe=root/'exe'; exe.mkdir(); (exe/'Tool A.exe').write_bytes(b'old exe')
            old=1_700_000_000; os.utime(exe/'Tool A.exe',(old,old)); os.utime(source,(old+10,old+10))
            result=scan(root,local_exe_dir=exe,drive_exe_dir=root/'drive-exe',drive_source_dir=root/'drive-source')
            row=result['entries'][0]
            self.assertTrue(row['requires_rebuild'])
            self.assertEqual(row['source_modification_status'],'source_newer_than_exe')
            record_test(root,'a','passed','1 focused test passed',['test_a.py'])
            result=scan(root,local_exe_dir=exe,drive_exe_dir=root/'drive-exe',drive_source_dir=root/'drive-source')
            self.assertEqual(result['entries'][0]['regression_test_results']['status'],'passed')
