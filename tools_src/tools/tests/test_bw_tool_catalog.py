"""Offline catalog checks. No game, external processes or network required."""
import json
from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import bw_tool_catalog as catalog


class CatalogTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / 'tools'
        self.folder.mkdir()
        self.lib = catalog.Library(self.folder)
        self.groups = [('Maps', '', [('a', 'Map Maker', 'Rooms', 0, 'objects'),
                                    ('b', 'Materials', 'Paint', 0, 'texture')])]

    def test_all_windows_exactly_once(self):
        groups, errors = catalog.station_groups(TOOLS, ())
        keys = [row[0] for _, _, rows in groups for row in rows]
        self.assertFalse(errors)
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(set(keys), {p.stem for p in TOOLS.glob('*.pyw')} - catalog.SKIP)

    def test_no_tool_execution_or_duplicate_shortcuts(self):
        p = self.folder / 'bw_all_tools.pyw'
        p.write_text('FIRST = %r\nOTHERS = []\nraise SystemExit(5)' % self.groups)
        (self.folder / 'new_tool.pyw').write_text('raise SystemExit(6)')
        groups, _, errors = catalog.discover(self.folder, studios=())
        self.assertFalse(errors)
        self.assertIn('new_tool', [r[0] for _, _, rows in groups for r in rows])
        for studio in ('bw_character_studio', 'bw_map_studio'):
            (self.folder / (studio + '.pyw')).write_text('GROUPS = []')
        merged, errors = catalog.station_groups(self.folder, [('Shortcuts', [('a.pyw', 'My map', 'Start')])])
        self.assertFalse(errors)
        self.assertEqual([r[1] for _, _, rows in merged for r in rows if r[0] == 'a'], ['My map'])
        self.assertEqual(self.lib.select(merged, 'objects')[0][2][0][1], 'My map')

    def test_broken_menu_survives(self):
        (self.folder / 'bw_all_tools.pyw').write_text('FIRST = [(1, 2, 3)]')
        groups, _, errors = catalog.discover(self.folder, studios=())
        self.assertTrue(errors)
        self.assertEqual(groups[0][2][0][0], 'bw_all_tools')

    def test_missing_registered_tool(self):
        registry = self.folder / 'registry'
        registry.mkdir()
        (registry / 'bad.json').write_text('[')
        (registry / 'missing.json').write_text(json.dumps(dict(script='tools/missing.pyw', name='Gone')))
        groups, _, _ = catalog.discover(self.folder, self.groups, studios=())
        self.assertEqual(groups[-1][2][0][1], 'Gone')
        self.assertIn('missing.pyw', catalog.problem(self.folder, 'missing'))

    def test_check_without_importing(self):
        (self.folder / 'a.pyw').write_text('import bw_helper\nraise SystemExit(1)')
        (self.folder / 'b.pyw').write_text('if :')
        problems = catalog.check(self.folder, ['a', 'b', '../bad'])
        self.assertIn('bw_helper.py', problems['a'])
        self.assertIn('line 1', problems['b'])
        self.assertIn('Invalid', problems['../bad'])
        (self.folder / 'bw_helper.py').write_text('raise RuntimeError()')
        self.assertFalse(catalog.problem(self.folder, 'a'))
        (self.folder / 'bw_helper.py').write_text('if :')
        self.assertIn('line 1', catalog.problem(self.folder, 'a'))
        self.assertFalse((self.folder / '__pycache__').exists())

    def test_search_and_states(self):
        self.assertTrue(catalog.matches('ALL enemies', '', ('movement_tool', '', '', 0, '')))
        self.assertTrue(catalog.matches('missing-objects', '', ('bw_one_click', '', '', 0, '')))
        self.assertEqual(self.lib.select(self.groups, 'mapmaker OBJECTS')[0][2][0][0], 'a')
        self.assertEqual(self.lib.select(self.groups, mode='Needs attention', problems={'b': 'file'})[0][2][0][0], 'b')
        self.assertFalse(self.lib.select(self.groups, 'rooms', mode='Open', opened=['b']))

    def test_export_has_no_raw_errors_or_player_data(self):
        self.lib.toggle('b')
        manifest = catalog.write_manifest(self.folder, self.groups, {'a': 'private details'})
        payload = manifest.read_text(encoding='utf-8')
        self.assertNotIn('private details', payload)
        self.assertNotIn('pinned', payload)
        doc = json.loads(payload)
        self.assertEqual(doc['totalTools'], 2)
        self.assertEqual(doc['upgradedTools'], 0)
        self.assertEqual([r['findings'][0]['severity'] for r in doc['tools']], ['error', 'info'])
        self.assertFalse(any(r['status'] == 'bo7-ready' for r in doc['tools']))

    def test_two_studios_and_corrupt_preferences(self):
        other = catalog.Library(self.folder)
        self.lib.toggle('a')
        other.toggle('b')
        self.lib.opened('a')
        other.opened('b')
        (self.lib.folder / 'junk.pin.json').write_text('{')
        self.lib.reload()
        self.assertEqual(self.lib.pins, {'a', 'b'})
        self.assertEqual([r[0] for r in self.lib.select(self.groups, mode='Recent')[0][2]], ['b', 'a'])
        self.lib.toggle('a')
        other.reload()
        self.assertEqual(other.pins, {'b'})
        other.opened('a')
        other.opened('stale_tool')
        self.assertEqual(other.quick(self.groups), [('b', 'Materials'), ('a', 'Map Maker')])
        with self.assertRaises(ValueError):
            other.toggle('../other')

    def test_cached_checks_still_catch_same_size_edits_and_removals(self):
        window = self.folder / "sample.pyw"
        helper = self.folder / "bw_helper.py"
        window.write_text("import bw_helper")
        helper.write_text("x=1")
        cache = {}
        def scan():
            return catalog.check(self.folder, ['sample'], cache)
        self.assertFalse(scan())
        self.assertEqual(len(cache), 2)
        self.assertFalse(scan())
        helper.write_text("x=!")
        self.assertIn("line 1", scan()['sample'])
        helper.write_text("x=2")
        self.assertFalse(scan())
        helper.rename(self.folder / "old.py")
        self.assertIn("Missing", scan()['sample'])


if __name__ == '__main__':
    unittest.main()
