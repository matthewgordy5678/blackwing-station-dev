"""Tests for bw_clean_host.py, on the real example host dump shipped
with map_hide (ashes_blank_host.json — synthetic data, real shape)."""
import importlib.util
import json
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent.parent / "bw_clean_host.py"
spec = importlib.util.spec_from_file_location("clean_host", TOOL)
ch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ch)

DUMP = (Path(__file__).resolve().parent.parent.parent / "map_hide"
        / "examples" / "ashes_blank_host.json")


def plan(**kw):
    data = json.loads(DUMP.read_text(encoding="utf-8"))
    return ch.build_plan(data["entities"], **kw)


class CleanHostTests(unittest.TestCase):
    def test_removes_host_gameplay_and_props(self):
        p = plan()
        removed = {r["id"] for r in p["remove"]}
        for eid in ("ashes_door_main", "ashes_perk_jug", "ashes_mystery_box",
                    "ashes_wallbuy_sign", "zombie_spawner_01", "riser_01",
                    "ashes_crate_01", "ashes_statue_01"):
            self.assertIn(eid, removed)
        # 11, not 12: the fountain centre has no model and no name, so
        # it cannot be matched exactly in game — kept since the v3
        # hardening that followed Claude 9's bw_map_content finding.
        self.assertEqual(len(removed), 11)

    def test_keeps_player_start_brush_and_unknown(self):
        p = plan()
        kept = {r["id"] for r in p["keep"]}
        self.assertEqual(kept, {"player_start_01",
                                "ashes_fountain_basin_brush",
                                "ashes_fountain_center",
                                "ashes_mystery_thing"})

    def test_categories(self):
        p = plan()
        by_id = {r["id"]: r["why"] for r in p["remove"]}
        self.assertEqual(by_id["ashes_mystery_box"], "mystery box")
        self.assertEqual(by_id["ashes_door_main"], "doors")
        self.assertEqual(by_id["zombie_spawner_01"], "zombie spawns")

    def test_gsc_shape_and_zero_rule(self):
        gsc = ch.emit_gsc(plan(), "imp_kino")
        self.assertIn("getentarray", gsc)
        self.assertIn("e delete();", gsc)
        self.assertIn("distance2d", gsc)
        self.assertNotIn("= 0;", gsc)
        self.assertNotIn(", 0,", gsc)

    def test_player_starts_only_with_flag(self):
        p = plan(remove_player_starts=True)
        self.assertIn("player_start_01", {r["id"] for r in p["remove"]})


if __name__ == "__main__":
    unittest.main()
