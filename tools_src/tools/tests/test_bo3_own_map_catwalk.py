"""Offline checks for reusable authored surfaces in the existing own-map pipeline."""
import json
import os
import shutil
import tempfile
from pathlib import Path
import subprocess
import sys
import unittest

TOOLS = Path(__file__).resolve().parents[1]
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))

import bo3_own_map_extras as extras  # noqa: E402
import bo3_own_map_script as script  # noqa: E402

SIDE = ROOT / "data" / "own_maps" / "zm_theater_surface_additions.json"


class KinoCatwalkOfflineTests(unittest.TestCase):
    def setUp(self):
        self.payload = json.loads(SIDE.read_text(encoding="utf-8"))
        self.recipe = {"map": "zm_theater", "extras": None}

    def test_manual_floor_rows_are_data_driven_and_map_scoped(self):
        rows = extras.solid(self.recipe, {"floors": [], "points": []}, [0, 0, 0])
        self.assertEqual(rows, self.payload["floors"])
        self.assertEqual(len(rows), self.payload["collision_carrier_budget"]["count"])
        other = extras.solid({"map": "zm_prototype", "extras": None}, {"floors": [], "points": []}, [0, 0, 0])
        self.assertEqual(other, [])

    def test_budget_and_all_four_weapon_footings_are_validated(self):
        payload = extras.surface_additions(self.recipe)
        budget = payload["collision_carrier_budget"]
        self.assertTrue(extras.validate_surface_additions(payload))
        self.assertEqual(budget["count"], 31)
        self.assertEqual(budget["reported_safety_cap"], 32)
        self.assertEqual(budget["headroom"], 1)
        anchors = {anchor["id"] for anchor in payload["required_surface_anchors"] if anchor["id"].startswith("wallbuy_")}
        self.assertEqual(anchors, {
            "wallbuy_raygun", "wallbuy_raygun2", "wallbuy_dg2", "wallbuy_thundergun"
        })
        self.assertEqual(len(payload["required_surface_anchors"]), 12)

    def test_four_visual_barricades_keep_source_provenance_separate(self):
        rows = extras.barricade_rows(self.recipe)
        self.assertEqual(len(rows), 4)
        self.assertEqual(sum(row["provenance"] == "source-backed" for row in rows), 3)
        self.assertEqual(rows[-1]["provenance"], "Blackwing-authored proposal; not in original source")
        self.assertEqual(
            [row["pos"] for row in rows[:3]],
            [[100.0, 1780.0, 383.0], [656.0, 1500.0, 383.0], [-736.0, 1400.0, 383.0]],
        )
        self.assertEqual(sum(len(row["board_heights"]) for row in rows), 12)

    def test_script_and_gun_package_include_all_four_catwalk_buys(self):
        plan = {"floors": [], "walls": [], "points": [], "links": [], "guard": [], "guard_box": [0.0, 0.0, 0.0]}
        recipe = {
            "map": "zm_theater", "host": "zm_sat_firefly", "title": "Kino der Toten", "start": [0, 0, 0],
            "start_floor": 0, "floor_box": [-1000, 1000, -100, 1000, 2500, 800],
            "doors": [], "props": [], "power": None, "extras": None,
        }
        generated = script.data(0, recipe, plan, [], [0, 0, 0])
        for weapon, cost in (("raygun", 5000), ("raygun2", 6000), ("dg2", 7500), ("thundergun", 8500)):
            self.assertEqual(generated.count(f'bw_kib_rgun("{weapon}");'), 1)
            self.assertIn(f', {cost}, "', generated)
        self.assertEqual(generated.count('bw_kib_wallgun("sat_ar_eagle_mp"'), 4)
        self.assertEqual(generated.count('bw_m_board("p7_zm_der_teleporter_mf_ladder"'), 12)
        self.assertTrue({"raygun", "raygun2", "dg2", "thundergun"}.issubset(set(script.guns_of("zm_theater", recipe))))

    def test_board_helper_is_included_in_the_shared_generated_engine(self):
        plan = {"floors": [], "walls": [], "points": [], "links": [], "guard": [], "guard_box": [0.0, 0.0, 0.0]}
        recipe = {
            "map": "zm_theater", "host": "zm_sat_firefly", "title": "Kino der Toten", "start": [0, 0, 0],
            "start_floor": 0, "floor_box": [-1000, 1000, -100, 1000, 2500, 800],
            "doors": [], "props": [], "power": None, "extras": None,
        }
        generated = script.data(0, recipe, plan, [], [0, 0, 0])
        old_walk = script.WALK
        # 12-07 (Claude 4): the engine reads <recipes>/<map>/recipe.json for its field steps (wall-buy repricing etc.).
        # Without recipes= it read the REAL E:/_own Kino recipe (11 wall-buys) against this fixture's data (0 wall guns)
        # -> "0 wall guns vs 11 recipe wall-buys" since APPLY-086. Give it this fixture's own recipe, and no overlays
        # (the live Kino overlay's base is for the real map, not for this synthetic one). Generator unchanged.
        rdir = tempfile.mkdtemp(prefix="catwalk_recipe_")
        os.makedirs(os.path.join(rdir, "zm_theater"))
        with open(os.path.join(rdir, "zm_theater", "recipe.json"), "w", encoding="utf-8") as f:
            json.dump(recipe, f)
        try:
            script.WALK = {}
            engine = script.engine([("zm_theater", generated)], overlays="", recipes=rdir)
        finally:
            script.WALK = old_walk
            shutil.move(rdir, rdir + "_done")   # no deletions (project rule); temp dir left for OS cleanup
        self.assertIn("bw_m_board(model, x, y, z, yaw, board_z, scale)", engine)
        self.assertEqual(engine.count('bw_m_board("p7_zm_der_teleporter_mf_ladder"'), 12)

    def test_surface_validation_rejects_bad_budget_and_uncovered_anchor(self):
        bad_budget = dict(self.payload)
        bad_budget["floors"] = list(self.payload["floors"])
        bad_budget["collision_carrier_budget"] = dict(self.payload["collision_carrier_budget"])
        bad_budget["collision_carrier_budget"]["count"] += 1
        with self.assertRaisesRegex(ValueError, "declares .* found .* floor carriers"):
            extras.validate_surface_additions(bad_budget)

        uncovered = dict(self.payload)
        uncovered["floors"] = list(self.payload["floors"])
        uncovered["required_surface_anchors"] = [{"id": "missing", "pos": [9000, 9000, 383]}]
        with self.assertRaisesRegex(ValueError, "missing.*not covered"):
            extras.validate_surface_additions(uncovered)

    def test_manual_floor_guard_merges_with_source_guard(self):
        plan = {"guard_box": [0.0, 0.0, 0.0], "guard": [[0, 0, ["0,8,14"]]]}
        merged = extras.guard_rows(self.recipe, plan)
        self.assertTrue(any(row[2] for row in merged))
        self.assertIn([0, 0, ["0,8,14"]], merged)
        self.assertGreater(len(merged), 1)

    def test_guard_merge_preserves_multiple_heights_for_one_cell(self):
        result = extras.merge_guard_rows(
            [[-1, 0, ["1,120,14"]]],
            [[-1, 0, ["1,304,14", "2,120,14"]]],
        )
        self.assertEqual(result, [[-1, 0, ["1,120,14,304,14", "2,120,14"]]])

    def test_existing_script_emits_added_collision_rows_and_guard(self):
        plan = {"floors": [], "walls": [], "points": [], "links": [], "guard": [], "guard_box": [0.0, 0.0, 0.0]}
        recipe = {
            "map": "zm_theater", "host": "zm_sat_firefly", "title": "Kino der Toten", "start": [0, 0, 0],
            "start_floor": 0, "floor_box": [-1000, 1000, -100, 1000, 2500, 800],
            "doors": [], "props": [], "power": None, "extras": None,
        }
        generated = script.data(0, recipe, plan, [], [0, 0, 0])
        expected = self.payload["collision_carrier_budget"]["count"]
        self.assertIn(f"level.bw_m_pieces = {expected};", generated)
        self.assertIn("bw_a_row(", generated)
        self.assertIn("bw_f_row(", generated)

    def test_help_is_available_without_optional_analysis_dependencies(self):
        script_path = str(TOOLS / "bo3_solid_map.py")
        argv = [script_path, "--help"]
        runner = (
            "import builtins, runpy, sys\n"
            "original_import = builtins.__import__\n"
            "def blocked(name, *args, **kwargs):\n"
            "    if name in {'numpy', 'bo3_map_room_to_ff'}:\n"
            "        raise ModuleNotFoundError('blocked for dependency-free help check')\n"
            "    return original_import(name, *args, **kwargs)\n"
            "builtins.__import__ = blocked\n"
            f"sys.argv = {argv!r}\n"
            "try:\n"
            "    runpy.run_path(sys.argv[0], run_name='__main__')\n"
            "except SystemExit as exc:\n"
            "    sys.exit(exc.code)\n"
        )
        result = subprocess.run([sys.executable, "-c", runner], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("usage:", result.stdout.lower())

    def test_walk_reports_missing_numpy_as_actionable_cli_error(self):
        script_path = str(TOOLS / "bo3_solid_map.py")
        stops = " ".join(",".join(str(value) for value in point) for point in self.payload["walk_stops"][:2])
        argv = [script_path, "--walk", str(SIDE), "--stops", stops]
        runner = (
            "import builtins, runpy, sys\n"
            "original_import = builtins.__import__\n"
            "def blocked(name, *args, **kwargs):\n"
            "    if name == 'numpy':\n"
            "        raise ModuleNotFoundError('blocked for dependency diagnostic check')\n"
            "    return original_import(name, *args, **kwargs)\n"
            "builtins.__import__ = blocked\n"
            f"sys.argv = {argv!r}\n"
            "try:\n"
            "    runpy.run_path(sys.argv[0], run_name='__main__')\n"
            "except SystemExit as exc:\n"
            "    sys.exit(exc.code)\n"
        )
        result = subprocess.run([sys.executable, "-c", runner], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 2, result.stderr + result.stdout)
        self.assertIn("NumPy is required", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_offline_walk_cli_passes_entire_candidate_route(self):
        stops = " ".join(",".join(str(value) for value in point) for point in self.payload["walk_stops"])
        result = subprocess.run(
            [sys.executable, str(TOOLS / "bo3_solid_map.py"), "--walk", str(SIDE), "--stops", stops],
            capture_output=True, text=True, timeout=60, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        report = json.loads(result.stdout)
        self.assertFalse(report["live_walkability_verified"])
        self.assertEqual(len(report["legs"]), len(self.payload["walk_stops"]) - 1)
        self.assertTrue(all(leg["ok"] for leg in report["legs"]))
        stops = {tuple(point) for point in self.payload["walk_stops"]}
        for buy in self.payload["wall_buys"]:
            self.assertIn(tuple(buy["pos"]), stops)


if __name__ == "__main__":
    unittest.main(verbosity=2)
