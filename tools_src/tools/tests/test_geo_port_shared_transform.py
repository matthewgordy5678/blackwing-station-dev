"""Coordinate-contract tests for the legacy brush-based room loader.

These tests cover offline record generation only. They do not certify the
generated GSC or its stock collision workaround inside BO7.
"""
from __future__ import annotations

import sys
import os
import contextlib
import io
import tempfile
import unittest
import json
from pathlib import Path
from unittest import mock

PROJECT = Path(__file__).resolve().parents[2]
TOOLS = PROJECT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import bo3_room_to_bo7_geo as geo  # noqa: E402
from bo7_native.modular_room_adapter import MapCoordinateTransform  # noqa: E402


class GeoPortSharedTransformTests(unittest.TestCase):
    def test_cli_help_exits_before_geo_or_live_test_generation(self):
        with mock.patch.object(geo, "run_geo", side_effect=AssertionError("map package build must not run")), \
             mock.patch.object(geo, "run_probe", side_effect=AssertionError("runtime probe generation must not run")), \
             contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                geo.main(["--help"])
        self.assertEqual(raised.exception.code, 0)

    def test_brush_geo_port_uses_same_saved_map_maker_anchor(self):
        # MUSTAFAR-ANCHOR-220c: Mustafar is pinned to its room.json frame, so the saved-anchor path is tested on Harvest
        with tempfile.TemporaryDirectory() as temp:
            maps = os.path.join(temp, "data", "maps")
            os.makedirs(maps)
            with open(os.path.join(maps, "imp_harvest_start.json"), "w", encoding="utf-8") as fh:
                json.dump({"anchor_bo3": [-320, -256, 0]}, fh)
            anchor, basis = geo.bo3_anchor("harvest", project_root=temp)
        self.assertEqual(anchor, [-320.0, -256.0, 0.0])
        self.assertEqual(basis, "map_project:imp_harvest_start.json")

    def test_mustafar_geo_anchor_is_the_room_json_frame_not_the_saved_anchor(self):   # MUSTAFAR-ANCHOR-220c
        with tempfile.TemporaryDirectory() as temp:
            maps = os.path.join(temp, "data", "maps")
            os.makedirs(maps)
            with open(os.path.join(maps, "imp_mustafar.json"), "w", encoding="utf-8") as fh:
                json.dump({"anchor_bo3": [-944, -3504, 118]}, fh)
            anchor, basis = geo.bo3_anchor("mustafar", project_root=temp)
        self.assertEqual(anchor, [-960.0, -3520.0, 128.0])
        self.assertEqual(basis, "room_json_start_frame")
        self.assertEqual(geo.bo3_anchor("mustafar", "1 2 3"), ([1.0, 2.0, 3.0], "--anchor-bo3"))

    def test_mustafar_frame_is_the_same_in_all_three_generators(self):   # MUSTAFAR-ANCHOR-220b/c
        import bo3_map_to_bo7, mustafar_to_kronos
        frame = tuple(geo.ROOM_JSON_FRAME["mustafar"])
        self.assertEqual(tuple(bo3_map_to_bo7.PRESETS["mustafar"]["anchor_bo3"]), frame)
        self.assertEqual(tuple(mustafar_to_kronos.ORIGIN), frame)

    def _plan(self, *, scale=1.0):
        anchor = [100.0, 200.0, 30.0]
        transform = geo._geo_loader_coordinate_transform(anchor, unit_scale=scale)
        return {
            "map": "fixture",
            "catalog": "fixture_catalog",
            "anchor_bo3": anchor,
            "coordinate_transform": transform.to_dict(),
            "rooms": [{
                "room": "hall",
                "bounds": {"x0": 80.0, "y0": 180.0, "x1": 120.0, "y1": 220.0,
                           "floor_z": 30.0, "ceiling_z": 90.0},
                "tiles": [{"cls": "carrier", "pos": [110.0, 210.0, 50.0],
                           "ang": [0.0, 90.0, 0.0], "scale": 1.0, "flag": "w"}],
                "doors": [],
            }],
        }

    def test_geo_anchor_transform_uses_canonical_contract_and_is_unverified(self):
        transform = geo._geo_loader_coordinate_transform([100, 200, 30])
        self.assertIsInstance(transform, MapCoordinateTransform)
        self.assertEqual(transform.transform_point([100, 200, 30]), (0.0, 0.0, 0.0))
        self.assertEqual(transform.transform_point([110, 210, 50]), (10.0, 10.0, 20.0))
        self.assertFalse(transform.to_dict()["runtime_verified"])
        self.assertIn("unverified", transform.target_frame)

    def test_geo_rows_share_anchor_scale_and_room_floor_transform(self):
        plan = self._plan(scale=2.0)
        rows, room_rows = geo._geo_loader_records(plan)
        self.assertEqual(rows, ["carrier|20.0|20.0|40.0|0|90|0|2|w"])
        self.assertEqual(room_rows, ["hall|0.0|0.0|0.0|0|1|40.0|40.0"])

    def test_runtime_relative_point_scales_but_defers_live_yaw(self):
        transform = MapCoordinateTransform(
            source_origin=(100, 200, 30), host_anchor=(500, 600, 700),
            position_offset=(5, -3, 2), yaw_degrees=90, unit_scale=2)
        self.assertEqual(transform.transform_runtime_relative((110, 220, 50)), (20.0, 40.0, 40.0))
        self.assertEqual(transform.transform_point((110, 220, 50)), (465.0, 617.0, 742.0))

    def test_collision_pruner_removes_duplicate_proxy_without_losing_coverage(self):
        source_box = {"id": "wall", "purpose": "block", "collision": True,
                      "center": [0.0, 0.0, 0.0], "half": [16.0, 16.0, 16.0],
                      "yaw": 0.0, "band": [-16.0, 16.0], "tiling": {}}
        tile = {"cls": "carrier", "pos": [0.0, 0.0, 0.0], "ang": [0.0, 0.0, 0.0], "scale": 1.0}
        plan = {"rooms": [{"room": "room", "boxes": [source_box], "tiles": [dict(tile), dict(tile)],
                           "stats": {"doorways_blocked": []}}]}
        catalog = {"carrier": [64.0, 64.0, 64.0]}
        before = geo.global_check(plan, catalog)
        report = geo.prune_redundant_collision_tiles(plan, catalog)
        after = geo.global_check(plan, catalog)
        self.assertEqual(before["coverage"], 1.0)
        self.assertEqual(report["status"], "offline_sampled_coverage_preserved")
        self.assertEqual(report["pruned"], 1)
        self.assertEqual(len(plan["rooms"][0]["tiles"]), 1)
        self.assertEqual(after["coverage"], 1.0)
        self.assertEqual(after["doorways_blocked"] if "doorways_blocked" in after else [], [])

    def test_alignment_handoff_keeps_single_room_door_boundary_visible(self):
        plan = {"rooms": [{
            "room": "hall_ribbed_1", "zone": "halls_zone",
            "bounds": {"x0": -128, "y0": -1216, "x1": 128, "y1": -704,
                       "floor_z": 32, "ceiling_z": 288},
            "boxes": [], "player_start_points": [], "zombie_spawns": [],
            "doors": [{"target": "door_control", "zone_a": "halls_zone", "zone_b": "control_zone",
                       "bbox": [[-128, -768, 32], [128, -640, 128]]}],
            "stats": {"doorways_blocked": []}, "tiles": [],
        }]}
        report = geo.alignment_validation_from_plan(plan)
        self.assertEqual(report["audit"]["doorways"]["count"], 1)
        self.assertEqual(report["audit"]["doorways"]["checks"][0]["status"],
                         "offline_tile_clearance_clear")
        self.assertEqual(report["door_aware_room_routing"]["source_door_count"], 1)
        self.assertEqual(report["door_aware_room_routing"]["boundary_door_links"][0]["outside_zone"],
                         "control_zone")
        self.assertFalse(report["runtime_verified"])

    def test_fit_preview_does_not_mark_local_misses_as_global_when_neighbors_cover(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed")
        plan = {"map": "fixture", "catalog": "fixture", "scale_ok": False,
                "global_check": {"coverage": 1.0},
                "rooms": [{"room": "hall", "bounds": {"x0": 0, "y0": 0, "x1": 128, "y1": 128},
                           "boxes": [{"id": "wall", "kind": "brush", "purpose": "wall",
                                      "center": [64, 64, 64], "half": [8, 64, 64], "yaw": 0,
                                      "tiling": {"missed": [[64, 64, 64]]}}],
                           "tiles": [], "stats": {"min_coverage": 1.0},
                           "doors": [], "player_start_points": [], "zombie_spawns": []}]}
        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, "preview.png")
            self.assertTrue(geo.render_fit(plan, {}, path))
            with Image.open(path) as preview:
                pixels = preview.convert("RGB").tobytes()
                red = bytes((220, 30, 30))
                self.assertFalse(any(pixels[index:index + 3] == red for index in range(0, len(pixels), 3)))

    def test_generated_gsc_uses_same_anchor_relative_rows(self):
        plan = self._plan()
        script = geo.gen_loader_gsc("fixture", plan, "zm_sat_firefly")
        self.assertIn('carrier|10.0|10.0|20.0|0|90|0|1|w', script)
        self.assertIn('hall|0.0|0.0|0.0|0|1|20.0|20.0', script)
        self.assertIn("level.gp_fixture_base", script)
        self.assertIn("geo_fixture_yaw", script)

    def test_loader_rejects_double_applied_host_or_yaw_transform(self):
        plan = self._plan()
        plan["coordinate_transform"] = MapCoordinateTransform(
            source_origin=(100, 200, 30), host_anchor=(10, 0, 0)).to_dict()
        with self.assertRaisesRegex(ValueError, "host-anchor-relative"):
            geo._geo_plan_coordinate_transform(plan)
        plan["coordinate_transform"] = MapCoordinateTransform(
            source_origin=(100, 200, 30), host_anchor=(0, 0, 0), yaw_degrees=90).to_dict()
        with self.assertRaisesRegex(ValueError, "runtime yaw"):
            geo._geo_plan_coordinate_transform(plan)


if __name__ == "__main__":
    unittest.main()
