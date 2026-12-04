"""Integration checks for the existing world pipeline's BWR room package stage."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native import full_pipeline  # noqa: E402
from bo7_native.runtime_sdk import read_bwzone  # noqa: E402
from bo7_native.zone_package_builder import build_zone_package  # noqa: E402


class BWRPipelineIntegrationTests(unittest.TestCase):
    def test_existing_world_pipeline_emits_validated_room_archive_and_unverified_plan(self):
        source = TOOLS.parent / "data" / "spawn_bay_radiant.map"
        if not source.is_file():
            self.skipTest("repository Radiant sample map unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "world"
            build_zone_package("Blackwing Station", source, output, target="bo7",
                               search_roots=[source.parent])
            result = full_pipeline._prepare_bwr_room_artifacts(output, source, "Blackwing Station")
            self.assertTrue(Path(result["package"]).is_file())
            self.assertEqual(result["status"], "portable_blackwing_room_package_validated_offline")
            self.assertFalse(result["runtime_verified"])
            self.assertFalse(result["playable"])
            self.assertEqual(result["host_candidate"]["map"], "zm_sat_ruby")
            self.assertEqual(result["host_candidate"]["status"], "candidate_unverified_in_game")
            plan = json.loads(Path(result["plan_path"]).read_text(encoding="utf-8-sig"))
            self.assertFalse(plan["playable"])
            self.assertFalse(plan["collision_plan"]["runtime_verified"])
            self.assertFalse(plan["navigation_plan"]["runtime_verified"])
            with read_bwzone(result["package"]) as package:
                self.assertEqual(package.validation["status"], "validated_offline_only")
                self.assertFalse(package.validation["runtime_ready"])
            self.assertTrue(source.is_file())


if __name__ == "__main__":
    unittest.main()
