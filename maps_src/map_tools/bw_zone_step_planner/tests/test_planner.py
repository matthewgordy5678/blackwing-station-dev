"""Tests for bw_zone_step_planner.py.

The log-parsing test uses the real SMZ Kino log format (line shape taken
from stock_mod_zones_kino_20261208_1259.log). Packing tests use synthetic
manifests with invented points.
"""
import importlib.util
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent.parent / "bw_zone_step_planner.py"
spec = importlib.util.spec_from_file_location("planner", TOOL)
planner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(planner)

KINO_LOG_LINES = [
    "13:01:48.685 bw_own_theater_00: zone kmod_bw_own_theater_00 served (mod.ff 160.4 MB, 4 companions; zone_load per_map: only its zone_maps' zone lists)",
    "13:01:48.713 bw_own_theater_01: zone kmod_bw_own_theater_01 served (mod.ff 161.9 MB, 4 companions; zone_load per_map: only its zone_maps' zone lists)",
    "13:01:48.891 bw_own_theater_coll2d: zone kmod_bw_own_theater_coll2d served (mod.ff 2.5 MB, 4 companions; zone_load per_map: only its zone_maps' zone lists)",
]


def zones(n, points=None):
    return [{"name": f"z{i}", "size_mb": 100.0,
             "points": points} for i in range(n)]


class PlannerTests(unittest.TestCase):
    def test_parse_real_log_shape(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "smz.log"
            p.write_text("\n".join(KINO_LOG_LINES), encoding="utf-8")
            zs = planner.zones_from_log(p)
        self.assertEqual(len(zs), 3)
        self.assertEqual(zs[0]["name"], "kmod_bw_own_theater_00")
        self.assertAlmostEqual(zs[0]["size_mb"], 160.4)

    def test_zone_cap_counts_our_zones_only(self):
        # Cap 13 applies to OUR zones only: host zones are context, not
        # charged. 14 of our zones -> stages of 13 + 1 (Claude 9 fix,
        # 2026-12-08: 13 own zones on Ashes played 12 min clean).
        stages = planner.plan_stages(zones(14), 6, 0, 13, 8_100_000)
        self.assertEqual(len(stages), 2)
        self.assertEqual(stages[0]["total_zones"], 13)
        self.assertEqual(stages[1]["total_zones"], 1)

    def test_points_cap_splits_stages(self):
        stages = planner.plan_stages(zones(4, points=3_000_000), 0, 0, 99, 8_100_000)
        self.assertEqual(len(stages), 2)  # 2 per stage under 8.1M

    def test_all_fit_one_stage(self):
        stages = planner.plan_stages(zones(11), 6, 0, 13, 8_100_000)
        self.assertEqual(len(stages), 1)

    def test_order_preserved(self):
        stages = planner.plan_stages(zones(14), 6, 0, 13, 8_100_000)
        flat = [z["name"] for s in stages for z in s["zones"]]
        self.assertEqual(flat, [f"z{i}" for i in range(14)])


if __name__ == "__main__":
    unittest.main()
