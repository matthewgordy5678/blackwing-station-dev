from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native import full_pipeline as pipeline  # noqa: E402


class FullProjectPipelineTests(unittest.TestCase):
    def _fixture(self, root: Path, names=("maps/a.map", "maps/b.map")):
        source = root / "source"
        workspace = root / "client"
        source.mkdir()
        for name in names:
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("// source", encoding="utf-8")
        output = workspace / "maps" / "converted" / "sample"
        output.mkdir(parents=True)
        batch_path = output / "batch_manifest.json"
        batch_path.write_text(json.dumps({"maps": [
            {"map": name, "status": "converted", "package": str(output / Path(name).with_suffix(".bwmap.zip"))}
            for name in names
        ]}), encoding="utf-8")
        return source, workspace, batch_path

    def _copy_report(self, batch_path):
        return {"selector_registration": {"package_manifest": str(batch_path), "id": "sample"},
                "client_state_path": "catalog.json", "native_loading_verified": False}

    def _mock_stages(self):
        return (
            mock.patch.object(pipeline, "compile_map_assets", return_value={
                "status": "source_package_ready", "totals": {"models": 1},
                "unresolved_references": [], "ambiguous_references": [], "package_path": "assets",
                "native_ready": False,
            }),
            mock.patch.object(pipeline, "build_zone_package", return_value={
                "world_summary": {"brushes": 1}, "zone_source_file": "zone.csv", "runtime_ready": False,
            }),
            mock.patch.object(pipeline, "compile_gameplay_contract", return_value={
                "offline_gameplay_contract_valid": True, "warnings": [],
                "bo7_runtime_launchable": False, "missing_runtime_hooks": ["REQ-03"],
            }),
            mock.patch.object(pipeline, "validate_and_probe_runtime", return_value={
                "native_registration_status": "blocked_missing_runtime_interface",
                "runtime_ready": False, "verified_in_game": False,
                "missing_runtime_requirements": [{"id": "REQ-03", "status": "missing"}],
            }),
            mock.patch.object(pipeline, "_prepare_bwr_room_artifacts", return_value={
                "status": "portable_blackwing_room_package_validated_offline",
                "runtime_verified": False, "playable": False,
            }),
        )

    def test_runs_each_source_map_and_keeps_runtime_blocked(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, workspace, batch_path = self._fixture(root)
            stages = self._mock_stages()
            for stage in stages:
                stage.start()
            try:
                with mock.patch.object(pipeline.bw_map_copy_paste, "copy_project",
                                       return_value=self._copy_report(batch_path)) as copy_project:
                    report = pipeline.run_project_pipeline("Sample", source, workspace)
                self.assertEqual(report["map_count"], 2)
                self.assertEqual(report["prepared_offline"], 2)
                self.assertEqual(report["failed"], 0)
                self.assertFalse(report["build_and_play_ready"])
                self.assertFalse(report["native_loading_verified"])
                self.assertEqual([row["status"] for row in report["maps"]], ["prepared_offline"] * 2)
                self.assertEqual(report["maps"][0]["stages"]["world"]["bwr_room"]["status"],
                                 "portable_blackwing_room_package_validated_offline")
                self.assertEqual(len(report["missing_runtime_requirements"]), 1)
                self.assertEqual(copy_project.call_count, 1)
                self.assertTrue(Path(report["report_path"]).is_file())
            finally:
                for stage in reversed(stages):
                    stage.stop()

    def test_map_stage_failure_is_reported_without_claiming_playable(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, workspace, batch_path = self._fixture(root, ("maps/a.map",))
            with mock.patch.object(pipeline.bw_map_copy_paste, "copy_project",
                                   return_value=self._copy_report(batch_path)), \
                 mock.patch.object(pipeline, "compile_map_assets", side_effect=RuntimeError("asset index failed")):
                report = pipeline.run_project_pipeline("Sample", source, workspace)
            self.assertEqual(report["failed"], 1)
            self.assertEqual(report["maps"][0]["status"], "failed")
            self.assertFalse(report["build_and_play_ready"])
            self.assertFalse(report["native_loading_verified"])

    def test_cancellation_before_map_stage_is_recorded(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, workspace, batch_path = self._fixture(root, ("maps/a.map",))
            cancel = mock.Mock(return_value=True)
            with mock.patch.object(pipeline.bw_map_copy_paste, "copy_project",
                                   return_value=self._copy_report(batch_path)):
                report = pipeline.run_project_pipeline("Sample", source, workspace, cancel=cancel)
            self.assertTrue(report["cancelled"])
            self.assertEqual(report["prepared_offline"], 0)
            self.assertEqual(report["maps"], [])

    def test_rejects_workspace_inside_original_project(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source"
            source.mkdir()
            with self.assertRaises(ValueError):
                pipeline.run_project_pipeline("Sample", source, source / "client")

    def test_map_coordinate_contract_is_explicit_and_selected_per_map(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, _workspace, _batch = self._fixture(root, ("maps/a.map", "maps/b.map"))
            config_a = {"schema": pipeline.MRA.COORDINATE_TRANSFORM_SCHEMA,
                        "source_origin": [1, 2, 3], "host_anchor": [100, 200, 300],
                        "position_offset": [0, 0, 0], "yaw_degrees": 90, "unit_scale": 1}
            config_b = {**config_a, "host_anchor": [400, 500, 600]}
            table = {"maps": {"maps/a.map": config_a, "b": config_b}}
            first, source_a = pipeline._coordinate_transform_for_map(source / "maps/a.map", {}, table, source)
            second, source_b = pipeline._coordinate_transform_for_map(source / "maps/b.map", {}, table, source)
            missing, missing_source = pipeline._coordinate_transform_for_map(source / "maps/c.map", {}, None, source)
            self.assertEqual(first["host_anchor"], [100, 200, 300])
            self.assertEqual(second["host_anchor"], [400, 500, 600])
            self.assertEqual(source_a, "caller_argument")
            self.assertEqual(source_b, "caller_argument")
            self.assertIsNone(missing)
            self.assertEqual(missing_source, "missing_explicit_host_anchor")


if __name__ == "__main__":
    unittest.main()
