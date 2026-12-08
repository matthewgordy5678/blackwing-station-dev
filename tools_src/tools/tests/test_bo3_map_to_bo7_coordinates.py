"""Shared coordinate contract regression tests for the legacy BO3 map exporter.

These tests validate offline generated coordinates and GSC text only. They do
not verify host-anchor behavior, collision, or gameplay inside BO7.
"""
from __future__ import annotations

import contextlib
import io
import os
import subprocess
import os as _os289, sys as _sys289  # ACTS-LOCK-TESTS-289
_t289 = _os289.path.dirname(_os289.path.dirname(_os289.path.abspath(__file__)))
if _t289 not in _sys289.path:
    _sys289.path.insert(0, _t289)
try:  # ACTS-LOCK-TESTS-289: acts.exe runs under the shared acts lock (bw_acts_lock); other commands pass through
    from bw_acts_lock import subprocess_run as _acts_run
except ImportError:  # pragma: no cover - tool copied without bw_acts_lock: old behaviour
    _acts_run = subprocess.run
import sys
import tempfile
import unittest
import json
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import bo3_map_to_bo7 as exporter  # noqa: E402
import bw_paths  # noqa: E402


class LegacyExporterCoordinateTests(unittest.TestCase):
    def test_cli_help_exits_before_map_loading_or_package_generation(self):
        with mock.patch.object(exporter, "load_rooms", side_effect=AssertionError("map loading must not run")), \
             mock.patch.object(exporter, "write_gsc", side_effect=AssertionError("script writing must not run")), \
             contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                exporter.main(["--help"])
        self.assertEqual(raised.exception.code, 0)

    def test_named_map_uses_saved_map_maker_anchor_and_keeps_start_offset(self):
        with tempfile.TemporaryDirectory() as temp:
            maps = os.path.join(temp, "data", "maps")
            os.makedirs(maps)
            with open(os.path.join(maps, "imp_mustafar.json"), "w", encoding="utf-8") as fh:
                json.dump({"anchor_bo3": [-944, -3504, 118]}, fh)
            anchor, basis = exporter.resolve_source_map_anchor(
                "mustafar", [-960, -3520, 156], project_root=temp)
        self.assertEqual(anchor, [-944.0, -3504.0, 118.0])
        self.assertEqual(basis, "map_project:imp_mustafar.json")
        transform = exporter.build_coordinate_transform(anchor)
        self.assertEqual(exporter.format_runtime_offset(transform, [-944, -3504, 118]), "0.0,0.0,0.0")
        self.assertEqual(exporter.format_runtime_offset(transform, [-960, -3520, 156]), "-16.0,-16.0,38.0")

    def test_shared_transform_applies_source_origin_scale_yaw_and_offset(self):
        tx = exporter.build_coordinate_transform(
            (100, 200, 30), yaw_degrees=90, unit_scale=2, position_offset=(5, -3, 2))
        self.assertEqual(exporter.format_runtime_offset(tx, (100, 200, 30)), "5.0,-3.0,2.0")
        self.assertEqual(exporter.format_runtime_offset(tx, (110, 220, 50)), "-35.0,17.0,42.0")
        self.assertEqual(exporter.transformed_facing(tx, (5, 30, 0)), [5.0, 120.0, 0.0])
        vec = tx.transform_vector((48, 0, 0))
        self.assertAlmostEqual(vec[0], 0.0)
        self.assertAlmostEqual(vec[1], 96.0)

    def test_gsc_uses_shared_anchor_for_start_and_every_spawn_category(self):
        tx = exporter.build_coordinate_transform(
            (100, 200, 30), yaw_degrees=90, unit_scale=2, position_offset=(5, -3, 2))
        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, "zm_blackwing_fixture.gsc")
            exporter.write_gsc(path, "fixture", "Fixture", "zm_sat_hornet", (100, 200, 30), "start",
                               False, [], [], [], [], [], [], [], ["hall"], coordinate_transform=tx)
            with open(path, encoding="utf-8") as fh:
                source = fh.read()
        self.assertNotIn("@START_OFFSET@", source)
        self.assertNotIn("@PLAYER_STEP_X@", source)
        self.assertNotIn("@UNIT_SCALE@", source)
        self.assertIn("level.bw_fixture_start = level.bw_fixture_base + (5, -3, 2);", source)
        # 242b (GetZero fix): a zero player step is written int("0"), never "pi * 0"
        self.assertIn('(int("0"), level.bw_fixture_pi * 96, 16)', source)
        self.assertNotIn("level.bw_fixture_pi * 0,", source)
        self.assertIn('level.bw_fixture_m.angles = (int("0"), float("90"), int("0"));', source)
        self.assertIn("level.bw_fixture_zs_pos[level.bw_fixture_zs_pos.size] = level.bw_fixture_base +", source)
        self.assertIn("shared-transform offset", source)

    def test_generated_gsc_compiles_when_local_acts_is_available(self):
        acts = bw_paths.acts()
        if not acts or not os.path.isfile(acts):
            self.skipTest("local ACTS compiler is not installed")
        tx = exporter.build_coordinate_transform(
            (100, 200, 30), yaw_degrees=90, unit_scale=2, position_offset=(5, -3, 2))
        with tempfile.TemporaryDirectory() as temp:
            source_path = os.path.join(temp, "zm_blackwing_fixture.gsc")
            exporter.write_gsc(source_path, "fixture", "Fixture", "zm_sat_hornet", (100, 200, 30), "start",
                               False, [], [], [], [], [], [], [], ["hall"], coordinate_transform=tx)
            result = _acts_run([acts, "gscc", "-g", "bo7_19", "-p", "pc", "-o",
                                     os.path.join(temp, "compiled"), source_path],
                                    capture_output=True, text=True, timeout=90)
        self.assertEqual(result.returncode, 0, (result.stdout + result.stderr)[-3000:])



class MustafarAnchor220bTests(unittest.TestCase):
    """MUSTAFAR-ANCHOR-220b: the Mustafar preset pins the room.json frame's start point, so a saved Map Maker anchor in
    data/maps/imp_mustafar.json (OBJ frame) can no longer shift the generated rows."""

    def test_mustafar_preset_pins_the_room_json_start_frame(self):
        self.assertEqual(exporter.PRESETS["mustafar"]["anchor_bo3"], (-960.0, -3520.0, 128.0))

    def test_preset_anchor_wins_over_a_saved_map_project_anchor(self):
        with tempfile.TemporaryDirectory() as temp:
            maps = os.path.join(temp, "data", "maps")
            os.makedirs(maps)
            with open(os.path.join(maps, "imp_mustafar.json"), "w", encoding="utf-8") as fh:
                json.dump({"anchor_bo3": [-944, -3504, 118]}, fh)
            anchor, basis = exporter.resolve_source_map_anchor(
                "mustafar", [-960, -3520, 128], exporter.PRESETS["mustafar"]["anchor_bo3"], project_root=temp)
        self.assertEqual(anchor, [-960.0, -3520.0, 128.0])
        self.assertEqual(basis, "explicit_transform_config")

if __name__ == "__main__":
    unittest.main()
