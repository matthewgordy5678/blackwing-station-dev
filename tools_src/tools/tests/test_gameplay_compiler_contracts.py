from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(r"C:\BO7 Kronos\blackwing_bo7_prototype\tools")
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native.gameplay_integration import compile_gameplay_world  # noqa: E402


class GameplayCompilerContractTests(unittest.TestCase):
    def _world(self, source: Path, nav: Path, script: Path, csc: Path) -> dict:
        brush = {
            "id": "e0_b0", "entity": "e0", "classname": "worldspawn",
            "materials": ["mustafar_floor", "clip"],
            "faces_iwmap": ["( 0 0 0 ) ( 0 1 0 ) ( 1 1 0 ) mustafar_floor 0 0 0 1 1"],
            "polyhedron": {"closed": True, "vertices": [[0, 0, 0], [1, 0, 0], [0, 1, 0]]},
        }
        return {
            "source_map": str(source),
            "bounds": {"min": [0, 0, 0], "max": [256, 256, 256]},
            "brush_count": 1,
            "brushes": [brush],
            "collision_candidates": [{"brush": "e0_b0", "bounds": [0, 0, 0, 256, 256, 256]}],
            "entities": [
                {"id": "e0", "keys": {"classname": "worldspawn"}},
                {"id": "e1", "keys": {"classname": "info_player_start", "origin": "32 40 8", "angles": "0 90 0"}},
                {"id": "e2", "keys": {"classname": "script_model", "targetname": "door_control", "origin": "64 80 8", "script_flag": "door_open"}},
                {"id": "e3", "keys": {"classname": "trigger_use", "targetname": "perk_activate", "origin": "80 80 8"}},
            ],
            "player_spawns": [{"entity_id": "e1", "origin": [32, 40, 8]}],
            "zombie_spawns": [],
            "triggers": [{"entity_id": "e3", "classname": "trigger_use"}],
            "lights": [{"entity_id": "light0", "origin": [8, 8, 64], "color": "1 0.4 0.1", "intensity": "2"}],
            "lighting_environment": {"schema": "blackwing.lighting_source/1", "source_only": True},
            "dependencies": {"dependencies": [
                {"source_path": str(nav), "kind": "nav"},
                {"source_path": str(script), "kind": "gsc"},
                {"source_path": str(csc), "kind": "csc"},
            ]},
        }

    def test_emits_source_preserving_collision_nav_and_interaction_artifacts(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            source_root = base / "source"
            source_root.mkdir()
            source = source_root / "room.map"
            nav = source_root / "room.nav"
            gsc = source_root / "room.gsc"
            csc = source_root / "room.csc"
            source.write_text("iwmap 4\n", encoding="utf-8")
            nav.write_bytes(b"BO3 NAV SOURCE")
            gsc.write_text("#namespace test;\nfunction main() {}\n", encoding="utf-8")
            csc.write_text("client script source", encoding="utf-8")
            out = base / "build" / "room"

            with patch("gsc_translate.translate_file", return_value={
                "out": str(out / "gameplay" / "scripts" / "bo7_drafts" / "room_bo7.gsc"),
                "stubs": {"bwstub_test": {"bo3": "test::unknown_call"}},
                "notes": ["unknown call preserved as stub"], "link": {"verdict": "links_with_stubs"},
            }):
                result = compile_gameplay_world(self._world(source, nav, gsc, csc), out)

            self.assertTrue(result["offline_gameplay_contract_valid"])
            self.assertFalse(result["native_collision_compiled"])
            self.assertFalse(result["native_navmesh_compiled"])
            self.assertFalse(result["gameplay_hooks_compiled"])
            self.assertFalse(result["bo7_runtime_launchable"])

            collision = json.loads((out / "collision_intermediate.json").read_text(encoding="utf-8"))
            self.assertTrue(collision["preserves_original_face_planes"])
            self.assertIn("mustafar_floor", collision["source_brushes"][0]["faces_iwmap"][0])
            self.assertEqual(collision["status"], "source_geometry_preserved_no_supported_bo7_clipmap_writer")

            navigation = json.loads((out / "navigation_intermediate.json").read_text(encoding="utf-8"))
            self.assertTrue(navigation["source_navigation_present"])
            self.assertFalse(navigation["generated_target_navmesh"])
            self.assertEqual(Path(navigation["source_navigation_files"][0]["package_path"]).read_bytes(), b"BO3 NAV SOURCE")

            gameplay = json.loads((out / "gameplay_entities.json").read_text(encoding="utf-8"))
            categories = {row["category"] for row in gameplay["all_classified_entities"]}
            self.assertIn("door_interaction_candidate", categories)
            self.assertIn("perk_interaction_candidate", categories)
            self.assertEqual(len(gameplay["trigger_candidates"]), 1)
            self.assertEqual(len(gameplay["player_spawn_candidates"]), 1)

            scripts = json.loads((out / "script_translation_report.json").read_text(encoding="utf-8"))
            self.assertEqual(scripts["unsupported_call_count"], 1)
            self.assertFalse(scripts["drafts_are_executable"])
            self.assertIn("unsupported_client_script", {row["translation_status"] for row in scripts["files"]})

    def test_no_navigation_or_spawns_are_warnings_not_fabricated_success(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            source = base / "room.map"
            source.write_text("iwmap 4\n", encoding="utf-8")
            world = {
                "source_map": str(source), "bounds": {"min": [0, 0, 0], "max": [64, 64, 64]},
                "brush_count": 1, "brushes": [{"id": "b0", "materials": ["metal"], "faces_iwmap": []}],
                "entities": [], "dependencies": {"dependencies": []},
            }
            out = base.parent / f"{base.name}_gameplay_out"
            result = compile_gameplay_world(world, out)
            nav = json.loads((out / "navigation_intermediate.json").read_text(encoding="utf-8"))
            self.assertFalse(nav["source_navigation_present"])
            self.assertEqual(nav["status"], "source_navmesh_missing")
            self.assertFalse(result["native_navmesh_compiled"])
            self.assertTrue(any("No related BO3 navigation" in message for message in result["warnings"]))
            self.assertFalse(result["bo7_runtime_launchable"])


if __name__ == "__main__":
    unittest.main()
