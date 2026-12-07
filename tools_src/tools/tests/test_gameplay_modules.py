from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native.gameplay_modules import MODULES, analyze_gameplay_modules  # noqa: E402
from bo7_native.gameplay_modules._base import analyze_module  # noqa: E402
from bo7_native.gameplay_modules.song import SPEC as SONG  # noqa: E402


class GameplayModuleTests(unittest.TestCase):
    def test_five_reusable_category_adapters_are_registered_once(self):
        self.assertEqual(
            [item.category for item in MODULES],
            ['trap', 'special_round', 'boss', 'song', 'easter_egg_step'],
        )
        self.assertEqual(len({item.category for item in MODULES}), 5)

    def test_missing_source_is_not_misreported_as_a_translation_failure(self):
        report = analyze_gameplay_modules([])
        self.assertTrue(all(item['status'] == 'not_possible' for item in report['modules']))
        self.assertFalse(report['runtime_verified'])

    def test_only_complete_evidence_catalog_mapping_is_marked_translated(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'outbreak_song.gsc'
            source.write_text('function play_song() { old_song_api(); }\n', encoding='utf-8')
            catalog = root / 'catalog.json'
            catalog.write_text(json.dumps({'mappings': {
                'old_song_api': {
                    'target_symbol': 'audio::play_song',
                    'evidence_ref': 'evidence/live.md#song-1',
                    'regression_fixture': 'tools/tests/fixtures/song.gsc',
                    'gameplay_category': 'song',
                },
            }}), encoding='utf-8')
            api_db = root / 'api.json'
            api_db.write_text(json.dumps({'names': {}, 'spaces': {}, 'functions': {}, 'builtins': {}}), encoding='utf-8')
            result = analyze_module(SONG, [source], catalog, api_db)

        api_call = next(row for row in result['functions'] if row['symbol'] == 'old_song_api')
        local = next(row for row in result['functions'] if row['symbol'] == 'play_song')
        self.assertEqual(api_call['status'], 'translated')
        self.assertEqual(api_call['target_symbol'], 'audio::play_song')
        self.assertEqual(local['status'], 'missing')
        self.assertFalse(result['runtime_verified'])

    def test_name_only_catalog_entry_remains_missing(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'outbreak_song.gsc'
            source.write_text('function play_song() { maybe_song_api(); }\n', encoding='utf-8')
            catalog = root / 'catalog.json'
            catalog.write_text(json.dumps({'mappings': {
                'maybe_song_api': {'target_symbol': 'audio::play_song'},
            }}), encoding='utf-8')
            api_db = root / 'api.json'
            api_db.write_text(json.dumps({'names': {}, 'spaces': {}, 'functions': {}, 'builtins': {}}), encoding='utf-8')
            result = analyze_module(SONG, [source], catalog, api_db)
        api_call = next(row for row in result['functions'] if row['symbol'] == 'maybe_song_api')
        self.assertEqual(api_call['status'], 'missing')


if __name__ == '__main__':
    unittest.main()
