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

import mustafar_to_kronos as mustafar


class MustafarTransformTests(unittest.TestCase):
    def test_every_generated_row_uses_the_shared_transform(self):
        transform = mustafar.build_coordinate_transform({
            "source_origin": list(mustafar.ORIGIN),
            "host_anchor": [100.0, 200.0, 300.0],
            "position_offset": [5.0, -3.0, 2.0],
            "yaw_degrees": 90.0,
            "unit_scale": 2.0,
        })
        row = mustafar.row("fixture", mustafar.ORIGIN[0] + 10,
                           mustafar.ORIGIN[1] + 20, mustafar.ORIGIN[2] + 30,
                           4, 30, 2, 1.5, transform)
        self.assertEqual(row, "fixture,-35.0,17.0,62.0,4,120,2,3")

    def test_legacy_default_remains_one_to_one_from_mustafar_origin(self):
        transform = mustafar.build_coordinate_transform()
        origin = transform.source_origin
        row = mustafar.row("fixture", origin[0] + 10,
                           origin[1] + 20, origin[2] + 30,
                           coordinate_transform=transform)
        self.assertEqual(row, "fixture,10.0,20.0,30.0,0,0,0,1")

    def test_saved_map_maker_anchor_is_not_used_for_room_json_rows(self):   # MUSTAFAR-ANCHOR-220b
        with tempfile.TemporaryDirectory() as temp:
            maps = os.path.join(temp, "data", "maps")
            os.makedirs(maps)
            with open(os.path.join(maps, "imp_mustafar.json"), "w", encoding="utf-8") as f:
                import json
                json.dump({"anchor_bo3": [-944, -3504, 118]}, f)
            origin, basis = mustafar.map_project_origin(temp)
        self.assertEqual(origin, [-960.0, -3520.0, 128.0])
        self.assertEqual(basis, "room_json_start_frame")

    def test_missing_map_project_anchor_gives_the_same_room_json_frame(self):
        with tempfile.TemporaryDirectory() as temp:
            origin, basis = mustafar.map_project_origin(temp)
        self.assertEqual(origin, list(mustafar.ORIGIN))
        self.assertEqual(basis, "room_json_start_frame")

    def test_cli_help_exits_before_asset_probe_or_any_write(self):
        with mock.patch.object(mustafar, "loadable", side_effect=AssertionError("asset probe must not run")):
            with contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    mustafar.main(["--help"])
        self.assertEqual(raised.exception.code, 0)

    def test_gsc_records_shared_transform_and_generated_rows(self):
        transform = mustafar.build_coordinate_transform({
            "source_origin": list(mustafar.ORIGIN),
            "host_anchor": [10.0, 20.0, 30.0],
            "yaw_degrees": 90.0,
            "unit_scale": 1.5,
        })
        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, "mustafar.gsc")
            mustafar.write_gsc(
                ['"fixture,1.0,2.0,3.0,0,90,0,1.5"'], [], [], [],
                coordinate_transform=transform, output_path=path)
            with open(path, encoding="utf-8") as f:
                source = f.read()
        self.assertIn("Shared transform:", source)
        self.assertIn("yaw=90 scale=1.5", source)
        self.assertIn("fixture,1.0,2.0,3.0,0,90,0,1.5", source)


if __name__ == "__main__":
    unittest.main()
