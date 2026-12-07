"""Offline tests for the source-backed own-map extras generator."""
import ast
import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import own_map_extras_data as X  # noqa: E402

ROOT = TOOLS.parent
OWN = Path(r"E:\zm_bo7_custom_ff\_own")
REAL_CASES = (
    ("zm_harvest_feast", ROOT / "data/quests/harvest_remedy.json", "offline_connected_component"),
    ("zm_prototype", ROOT / "data/quests/nacht_ee.json", "offline_connected_component"),  # NACHT-003: per-map start snap 50
    ("zm_theater", ROOT / "data/quests/kino_ee.json", "blocked_no_start_waypoint_within_snap_limit"),
)


def grid_fixture():
    points = [[float(x), float(y), 0.0] for y in (-640, -320, 0, 320, 640)
              for x in (-640, -320, 0, 320, 640)]
    point_index = {(int(p[0]), int(p[1])): i for i, p in enumerate(points)}
    links = [[] for _ in points]
    for (x, y), i in point_index.items():
        for nxt in ((x - 320, y), (x + 320, y), (x, y - 320), (x, y + 320)):
            if nxt in point_index:
                links[i].append(point_index[nxt])
    points.append([5000.0, 0.0, 0.0])  # disconnected island must never be selected
    links.append([])
    return {"format": "blackwing_solid_map", "points": points, "links": links}


class ExtrasData(unittest.TestCase):
    def test_map_maker_exposes_the_generator_in_its_existing_gui(self):
        source_path = ROOT / "tools/map_maker.pyw"
        source = source_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(source_path))
        methods = {node.name: node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
        self.assertIn("generate_own_map_extras", methods)
        self.assertIn("build_more_tab", methods)
        self.assertIn("self.generate_own_map_extras", ast.get_source_segment(source, methods["build_more_tab"]))
        action = ast.get_source_segment(source, methods["generate_own_map_extras"])
        self.assertIn("extras.build_from_dir", action)
        self.assertIn("self.run_fn", action)
        self.assertIn("offline candidates", action)
        registry = json.loads((ROOT / "tools/registry/map_maker.json").read_text(encoding="utf-8"))
        self.assertIn("tools\\own_map_extras_data.py", registry["helpers"])

    def test_writer_is_idempotent_and_backs_up_replaced_output(self):
        original_root = X.ROOT
        with tempfile.TemporaryDirectory() as td:
            X.ROOT = Path(td)
            try:
                output = Path(td) / "data" / "own_maps" / "test.json"
                first = {"value": 1}
                self.assertIsNone(X.write_result(first, output))
                self.assertIsNone(X.write_result(first, output))
                backup = X.write_result({"value": 2}, output)
                self.assertIsNotNone(backup)
                self.assertEqual(json.loads(backup.read_text(encoding="utf-8")), first)
                self.assertEqual(json.loads(output.read_text(encoding="utf-8")), {"value": 2})
            finally:
                X.ROOT = original_root

    def test_output_path_cannot_overwrite_map_or_quest_sources(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "source"
            source.mkdir()
            recipe = source / "recipe.json"
            solid = source / "solid.json"
            quest = Path(td) / "quest.json"
            for path in (recipe, solid, quest):
                path.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "outside the read-only source"):
                X.validate_output_path(source, quest, recipe)
            with self.assertRaisesRegex(ValueError, "outside the read-only source"):
                X.validate_output_path(source, quest, source / "generated.json")
            with self.assertRaisesRegex(ValueError, "outside the read-only source"):
                X.validate_output_path(source, quest, quest)
            safe = X.validate_output_path(source, quest, Path(td) / "out" / "report.json")
            self.assertEqual(safe.name, "report.json")

    def test_anchor_transform_and_waypoint_match(self):
        recipe = {"map": "zm_test", "title": "Test", "start": [0, 0, 0], "starts": [[0, 0, 0]], "start_yaw": 90}
        quest = {"frame": {"mode": "anchor", "bo3_anchor": [100, 0, 0]}, "steps": [
            {"id": "match", "name": "Match", "pos": [-100, 0, 0]},
            {"id": "far", "name": "Far", "pos": [4900, 0, 0]},
        ]}
        result = X.derive(recipe, grid_fixture(), quest, "fixture_quest.json")
        by_id = {row["id"]: row for row in result["ee_steps"]}
        self.assertEqual(by_id["match"]["bo3_pos"], [0.0, 0.0, 0.0])
        self.assertEqual(by_id["match"]["status"], "matched_reachable_waypoint")
        self.assertEqual(by_id["match"]["pos_bo3"], [0.0, 0.0, 0.0])
        self.assertEqual(by_id["far"]["status"], "no_reachable_waypoint_within_limit")
        self.assertGreater(by_id["far"]["nearest_distance"], 40)
        self.assertEqual(result["connectivity"]["reachable_count"], 25)
        self.assertTrue(all(p["pos_bo3"] != [5000, 0, 0] for p in result["trial_places"]))
        self.assertEqual(result["relics"], [])
        self.assertFalse(result["trial_places"][0]["arena_size_verified"])

    def test_snap_limit_cannot_be_raised_above_40(self):
        recipe = {"map": "zm_test", "start": [0, 0, 0], "starts": [[0, 0, 0]]}
        quest = {"steps": [{"id": "near", "pos": [39, 0, 0]}, {"id": "far", "pos": [40.01, 0, 0]}]}
        result = X.derive(recipe, grid_fixture(), quest, snap_units=40)
        steps = {row["id"]: row for row in result["ee_steps"]}
        self.assertEqual(steps["near"]["status"], "matched_reachable_waypoint")
        self.assertEqual(steps["far"]["status"], "no_reachable_waypoint_within_limit")
        with self.assertRaises(ValueError):
            X.derive(recipe, grid_fixture(), quest, snap_units=41)

    def test_rejects_invalid_or_one_way_graph_links(self):
        recipe = {"map": "zm_test", "start": [0, 0, 0]}
        bad = {"format": "blackwing_solid_map", "points": [[0, 0, 0], [1, 0, 0]], "links": [[1], []]}
        with self.assertRaisesRegex(ValueError, "one-way link"):
            X.derive(recipe, bad)
        bad["links"] = [[2], []]
        with self.assertRaisesRegex(ValueError, "invalid waypoint index"):
            X.derive(recipe, bad)

    @unittest.skipUnless(OWN.is_dir(), "own-map exports are not available on this machine")
    def test_harvest_nacht_and_kino_use_reachable_waypoints(self):
        for map_name, quest_path, expected_connectivity in REAL_CASES:
            map_dir = OWN / map_name
            if not (map_dir / "recipe.json").is_file() or not (map_dir / "solid.json").is_file():
                self.skipTest(f"missing recipe/solid export for {map_name}")
            if not quest_path.is_file():
                self.skipTest(f"missing quest source for {map_name}")
            with self.subTest(map=map_name):
                result = X.build_from_dir(map_dir, quest_path)
                solid = json.loads((map_dir / "solid.json").read_text(encoding="utf-8"))
                allowed = {tuple(round(float(v), 2) for v in p[:3]) for p in solid["points"]}
                self.assertEqual(result["map"], map_name)
                self.assertEqual(result["connectivity"]["status"], expected_connectivity)
                for step in result["ee_steps"]:
                    if step["status"] == "matched_reachable_waypoint":
                        self.assertLessEqual(step["distance"], 40.0)
                        self.assertIn(tuple(step["pos_bo3"]), allowed)
                if expected_connectivity == "offline_connected_component":
                    self.assertGreater(result["connectivity"]["reachable_count"], 0)
                    self.assertIsNotNone(result["portal"])
                    self.assertIn(tuple(result["portal"]["pos_bo3"]), allowed)
                    for trial in result["trial_places"]:
                        self.assertIn(tuple(trial["pos_bo3"]), allowed)
                else:
                    self.assertEqual(result["connectivity"]["reachable_count"], 0)
                    self.assertIsNone(result["portal"])
                    self.assertEqual(result["trial_places"], [])
                self.assertEqual(result["certification"], "offline_candidate_data_only")


if __name__ == "__main__":
    unittest.main(verbosity=2)
