from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native.gameplay_function_audit import build_audit  # noqa: E402


class GameplayFunctionAuditTests(unittest.TestCase):
    def test_stock_map_source_absence_is_not_possible_and_generated_port_is_separate(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            modules = root / 'gsc'
            modules.mkdir()
            harvest = modules / 'zm_harvest_feast.gsc'
            harvest.write_text(
                '#using scripts\\zm\\outbreak_song;\nfunction main() { play_song(); }\n',
                encoding='utf-8',
            )
            song = modules / 'outbreak_song.gsc'
            song.write_text('function play_song() { old_audio_call(); }\n', encoding='utf-8')
            ports = {}
            for name in ('nacht', 'kino', 'harvest'):
                path = root / f'{name}_port.gsc'
                path.write_text('function port() { stock_call(); }\n', encoding='utf-8')
                ports[name] = path
            catalog = root / 'catalog.json'
            catalog.write_text(json.dumps({'mappings': {
                'old_audio_call': {
                    'target_symbol': 'audio::play',
                    'evidence_ref': 'evidence/live.md#audio',
                    'regression_fixture': 'tools/tests/fixtures/audio.gsc',
                },
            }}), encoding='utf-8')
            api_db = root / 'api.json'
            api_db.write_text(json.dumps({'names': {}, 'spaces': {}, 'functions': {}, 'builtins': {}}), encoding='utf-8')
            report = build_audit(
                {'Nacht': root / 'missing_nacht.gsc', 'Kino': root / 'missing_kino.gsc', 'Harvest': harvest},
                {'Nacht': ports['nacht'], 'Kino': ports['kino'], 'Harvest': ports['harvest']},
                [modules], catalog, api_db,
            )

        self.assertEqual(report['maps']['Nacht']['original_bo3_source']['status'], 'not_possible')
        self.assertEqual(report['maps']['Kino']['original_bo3_source']['status'], 'not_possible')
        self.assertEqual(report['maps']['Nacht']['blackwing_port_script']['source_role'],
                         'Blackwing-generated map runtime GSC; not original BO3 source')
        harvest = report['maps']['Harvest']['original_bo3_source']
        self.assertEqual(harvest['status'], 'editable_source_scanned')
        self.assertEqual(harvest['unresolved_include_count'], 0)
        song_module = next(row for row in report['maps']['Harvest']['reusable_gameplay_modules']
                           if row['category'] == 'song')
        call = next(row for row in song_module['functions'] if row['symbol'] == 'old_audio_call')
        self.assertEqual(call['status'], 'translated')
        self.assertFalse(report['runtime_verified'])


if __name__ == '__main__':
    unittest.main()
