"""A Map Maker host build must not mutate a project's source or open editor data."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import map_import as MI  # noqa: E402
import map_maker_core as M  # noqa: E402


class MapImportBuildImmutabilityTests(unittest.TestCase):
    def test_build_repairs_are_confined_to_staging_copy(self):
        project = {
            "format": "blackwing_map_maker", "version": 1, "map": "imp_fixture",
            "title": "Fixture", "bo7map": "zm_sat_ruby", "builder": "import_pack",
            "anchor_bo3": [0, 0, 0], "anchor_bo7": [100, 200, 300], "yaw": 0,
            "budget": {"cap": 60, "base": 10}, "rooms": [], "walls": [], "props": [],
            "pads": [{"id": "pad_1", "a": [1, 2, 3], "b": [4, 5, 6]}],
            "player_spawns": [], "zombie_spawns": [], "perks": [], "buys": [],
        }
        before = copy.deepcopy(project)
        plan = {"total_tiles": 1, "rooms": [{"id": "r1", "tiles": [1]}]}

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            maps_dir = root / "source_maps"
            maps_dir.mkdir()
            source_path = maps_dir / "imp_fixture.json"
            source_bytes = json.dumps(before, indent=1).encode("utf-8")
            source_path.write_bytes(source_bytes)
            staging_mod = root / "staging" / "blackwing_import_fixture"

            def move_pad(build_project, *_args, **_kwargs):
                build_project["pads"][0]["a"] = [99, 99, 3]
                return 1

            with mock.patch.object(MI.M, "MAPS_DIR", str(maps_dir)), \
                 mock.patch.object(MI, "clear_start", return_value=(0.0, 0.0)), \
                 mock.patch.object(MI, "fit_rooms", return_value=plan), \
                 mock.patch.object(M, "derive_plan", return_value=(plan, {})), \
                 mock.patch.object(MI, "pads_off_tiles", side_effect=move_pad), \
                 mock.patch.object(MI, "room_free", return_value=10), \
                 mock.patch.object(MI, "unit_cap", return_value=10), \
                 mock.patch.object(MI, "machine_models", return_value=0), \
                 mock.patch.object(MI, "plan_props", return_value=0), \
                 mock.patch.object(MI, "gen_import_gsc", return_value=("// fixture", 0)), \
                 mock.patch.object(MI, "switch_state", return_value="OFF"):
                built = MI.build_pack(project, no_compile=True, mod=str(staging_mod),
                                      project_path=str(source_path), preflight=False, report=False)

            self.assertTrue(built)
            self.assertEqual(project, before, "build-time transforms must not mutate the editor's in-memory project")
            self.assertEqual(source_path.read_bytes(), source_bytes, "the original Map Maker JSON must remain byte-identical")
            adjusted_path = staging_mod / "build_adjusted_project.json"
            self.assertTrue(adjusted_path.is_file())
            adjusted = json.loads(adjusted_path.read_text(encoding="utf-8"))
            self.assertEqual(adjusted["pads"][0]["a"], [99, 99, 3])
            self.assertTrue((staging_mod / "scripts" / "zm_blackwing_import_imp_fixture.gsc").is_file())


if __name__ == "__main__":
    unittest.main()
