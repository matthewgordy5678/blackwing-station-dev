import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import room_to_kronos as room_export


class RoomExporterCoordinateTests(unittest.TestCase):
    def test_cli_help_exits_before_room_reads_or_package_writes(self):
        with mock.patch.object(room_export, "convert_room", side_effect=AssertionError("room conversion must not run")), \
             mock.patch.object(room_export, "write_json", side_effect=AssertionError("package write must not run")), \
             contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                room_export.main(["--help"])
        self.assertEqual(raised.exception.code, 0)

    def _room(self):
        return {
            "room_id": "coordinate_fixture",
            "room_name": "Coordinate Fixture",
            "box": [0.0, 0.0, 100.0, 50.0],
            "floor_z": 0.0,
            "ceiling": 80.0,
            "anchor": [50.0, 25.0, 0.0],
            "props": [{"id": 1, "model": "fixture_model", "origin": [11.0, 21.0, 31.0],
                       "angles": [0.0, 45.0, 0.0], "scale": [1.5, 1.5, 1.5]}],
            "gameplay": {"player_start_points": [{"origin": [11.0, 21.0, 31.0]}],
                         "doors": [{"origin": [12.0, 21.0, 31.0], "angles": [0.0, 90.0, 0.0]}],
                         "lights": [{"origin": [11.0, 21.0, 32.0], "radius": 10.0}]},
            "fit_boxes": [{"id": 4, "min": [10.0, 20.0, 30.0], "max": [12.0, 22.0, 32.0]}],
            "bo3_models": [{"model": "source_prop", "origin": [11.0, 21.0, 31.0],
                            "angles": [0.0, 45.0, 0.0], "scale": 1.0}],
        }

    def test_runtime_visual_collision_gameplay_use_same_transform(self):
        source = self._room()
        transform = room_export.coordinate_transform_for_room(source, {
            "source_origin": [10.0, 20.0, 30.0],
            "host_anchor": [100.0, 200.0, 300.0],
            "position_offset": [5.0, -3.0, 2.0],
            "yaw_degrees": 90.0,
            "unit_scale": 2.0,
        })

        placed = room_export.transform_room_package(source, transform)

        self.assertEqual(source["props"][0]["origin"], [11.0, 21.0, 31.0])
        self.assertEqual(placed["source_room_dimensions"], [100.0, 50.0, 80.0])
        self.assertEqual(placed["runtime_props"][0]["origin"], [103.0, 199.0, 304.0])
        self.assertEqual(placed["runtime_props"][0]["runtime_offset"], [3.0, -1.0, 4.0])
        self.assertEqual(placed["runtime_props"][0]["angles"], [0.0, 135.0, 0.0])
        self.assertEqual(placed["runtime_props"][0]["scale"], [3.0, 3.0, 3.0])
        self.assertEqual(placed["runtime_gameplay"]["player_start_points"][0]["origin"], [103.0, 199.0, 304.0])
        self.assertEqual(placed["runtime_gameplay"]["doors"][0]["origin"], [103.0, 201.0, 304.0])
        self.assertEqual(placed["runtime_gameplay"]["lights"][0]["radius"], 20.0)
        self.assertEqual(placed["runtime_collision_bounds"][0]["representation"],
                         "transformed_aabb_overapproximation")

    def test_room_gsc_uses_transformed_offsets_and_shared_anchor(self):
        source = self._room()
        transform = room_export.coordinate_transform_for_room(source, {
            "source_origin": [10.0, 20.0, 30.0],
            "host_anchor": [100.0, 200.0, 300.0],
            "position_offset": [5.0, -3.0, 2.0],
            "yaw_degrees": 90.0,
            "unit_scale": 2.0,
        })
        placed = room_export.transform_room_package(source, transform)

        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, "fixture.gsc")
            room_export.write_gsc(path, placed)
            with open(path, encoding="utf-8") as f:
                text = f.read()

        self.assertIn("fixture_model,3.0,-1.0,4.0,0,135,0,3", text)
        self.assertIn("base = (100.0, 200.0, 300.0);", text)
        self.assertEqual(placed["runtime_anchor"], [100.0, 200.0, 300.0])

    def test_all_rooms_can_share_one_map_extent_origin(self):
        rooms = [
            {"box": [-10.0, 0.0, 30.0, 20.0], "anchor": [10.0, 10.0, 0.0]},
            {"box": [30.0, 10.0, 70.0, 40.0], "anchor": [50.0, 25.0, 0.0]},
        ]
        common = room_export.map_extent_anchor(rooms)
        self.assertEqual(common, [30.0, 20.0, 0.0])
        left = room_export.coordinate_transform_for_room(rooms[0], shared_anchor=common)
        right = room_export.coordinate_transform_for_room(rooms[1], shared_anchor=common)
        self.assertEqual(left.to_dict(), right.to_dict())

    def test_map_export_uses_saved_bo3_project_anchor_instead_of_bounds_guess(self):
        with tempfile.TemporaryDirectory() as temp:
            maps = os.path.join(temp, "data", "maps")
            os.makedirs(maps)
            with open(os.path.join(maps, "imp_mustafar.json"), "w", encoding="utf-8") as f:
                import json
                json.dump({"anchor_bo3": [-944, -3504, 118]}, f)
            point, basis = room_export.configured_map_anchor(
                "mustafar", [{"box": [-1000, -4000, 1000, 1000]}], project_root=temp)
        self.assertEqual(point, [-944.0, -3504.0, 118.0])
        self.assertEqual(basis, "map_project:imp_mustafar.json")


if __name__ == "__main__":
    unittest.main()
