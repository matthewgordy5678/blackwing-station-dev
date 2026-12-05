from __future__ import annotations

import sys
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import bo3_solid_map as solid  # noqa: E402


class SolidMapRegressionTests(unittest.TestCase):
    def test_graph_seeds_small_island_missed_by_regular_sampling(self):
        # With every=3, neither cell meets the usual x/y sampling phase.
        cells = {(0, 0, 0), (1, 0, 0), (9, 9, 0)}
        points, links = solid.graph(cells, [0, 0, 0], every=3)
        self.assertEqual(len(points), 2)
        self.assertEqual(solid.graph_components(links), [1, 1])

    def test_graph_component_sizes_include_isolated_waypoints(self):
        self.assertEqual(solid.graph_components([[1], [0], [], [4], [3]]), [2, 2, 1])
        with self.assertRaisesRegex(ValueError, 'out of range'):
            solid.graph_components([[4]])

    def test_plan_keeps_the_final_floor_repair_result(self):
        first = ('C', 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        final_repair = ('L', 20.0, 0.0, 0.0, 0.0, 90.0, 0.0)
        calls = 0

        def fake_patch(rows, _seen, _lo, log=print):
            nonlocal calls
            calls += 1
            return rows + ([final_repair] if calls == 2 else [])

        with patch.object(solid, 'floors', return_value=[first]), \
             patch.object(solid, 'patch', side_effect=fake_patch), \
             patch.object(solid, 'seams', side_effect=lambda rows, *_a, **_k: rows), \
             patch.object(solid, 'floor_coverage', return_value={
                 'covered': 1, 'cell_count': 1, 'missing': 0, 'low': 0, 'high': 0,
             }), \
             patch.object(solid, 'walls', return_value=[]), \
             patch.object(solid, 'graph', return_value=([(0.0, 0.0, 0.0)], [[]])), \
             patch.object(solid, 'clear', side_effect=lambda points, *_a, **_k: points):
            result = solid.plan({(0, 0, 0)}, [0, 0, 0], log=lambda *_a: None)

        self.assertEqual(calls, 2)
        self.assertEqual(len(result['floors']), 2)
        self.assertEqual(result['floors'][1], ['L', 20.0, 0.0, 0.0, 0.0, 90.0, 0.0])

    def test_floor_coverage_reports_missing_cells_instead_of_hiding_them(self):
        result = solid.floor_coverage([], {(0, 0, 0), (1, 0, 0)}, [0, 0, 0], include_cells=True)
        self.assertEqual(result['missing'], 2)
        self.assertFalse(result['complete'])
        self.assertEqual(len(result['cells']['missing']), 2)

    def test_floor_guard_round_trip_preserves_negative_map_cells(self):
        cells = {(-9, -4, 2), (-8, -4, 3), (7, 11, -2)}
        packed = [[bx, by, entries] for (bx, by), entries in sorted(solid.guard(cells).items())]
        self.assertEqual(solid.decode_guard(packed, [-100, -100, -100]), cells)

    def test_help_is_an_offline_safe_exit(self):
        result = subprocess.run(
            [sys.executable, str(Path(solid.__file__).resolve()), '--help'],
            capture_output=True, text=True, timeout=10, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--audit-solid', result.stdout)
        self.assertIn('--rebuild-solid', result.stdout)

    def row_of_floor(self, skip=()):
        # 'L' lies: 134 x 85 x 32, its top at 0 once the script has lifted it by 5
        return [('L', 120.0 * i, 0.0, -21.0, 0.0, 0.0, 0.0) for i in range(5) if i not in skip]

    def test_walk_reaches_the_other_end(self):
        ok, way = solid.Walk(self.row_of_floor()).route((0, 0, 0), (480, 0, 0))
        self.assertTrue(ok)
        self.assertLess(abs(way[-1][0] - 480), 17)

    def test_walk_stops_at_a_hole_and_at_a_wall(self):
        deep = [('L', 120.0 * 2, 0.0, -521.0, 0.0, 0.0, 0.0)]
        self.assertFalse(solid.Walk(self.row_of_floor((2,)) + deep).route((0, 0, 0), (480, 0, 0))[0])
        wall = [('C', 240.0, 0.0, 62.0, 0.0, 0.0, 0.0)]
        self.assertFalse(solid.Walk(self.row_of_floor() + wall).route((0, 0, 0), (480, 0, 0))[0])

    def test_check_walk_reports_the_legs(self):
        data = {'floors': self.row_of_floor(), 'walls': []}
        self.assertEqual([q['ok'] for q in solid.check_walk(data, [(0, 0, 0), (240, 0, 0), (480, 0, 0)])], [True, True])


if __name__ == '__main__':
    unittest.main()
