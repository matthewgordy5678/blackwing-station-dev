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
    def _write_model_zone(self, root: Path, name: str, models: list[dict]) -> Path:
        path = root / name / "bw_models.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"models": models}), encoding="utf-8")
        return path

    def test_zone_point_budget_reports_exact_counts_and_remaining_headroom(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._write_model_zone(root, "zone_a", [{"name": "wall", "verts": 25}, {"name": "floor", "verts": 35}])
            self._write_model_zone(root, "zone_b", [{"name": "props", "verts": 20}])
            report = pipeline._geometry_zone_budget_report(
                {"brushes": 12, "planes": 74, "entities": 4}, [root],
                target="bo7", zone_point_reference=100,
            )
        self.assertEqual(report["model_zone_points"], 80)
        self.assertEqual(report["source_geometry_counts"]["brushes"], 12)
        self.assertEqual(report["source_geometry_counts"]["planes"], 74)
        self.assertEqual(report["status"], "near_reported_reference")
        self.assertEqual(report["headroom_points"], 20)
        self.assertTrue(report["point_metadata_complete"])
        self.assertFalse(report["runtime_verified"])
        self.assertIn("unverified_not_engine_ceiling", report["reference_kind"])
        self.assertTrue(report["warnings"])

    def test_budget_warning_triggers_at_reference_and_reports_overage(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._write_model_zone(root, "near", [{"verts": 90}])
            near = pipeline._geometry_zone_budget_report({}, [root], target="bo7", zone_point_reference=100)
            (root / "near" / "bw_models.json").write_text(json.dumps({"models": [{"verts": 105}]}), encoding="utf-8")
            over = pipeline._geometry_zone_budget_report({}, [root], target="bo7", zone_point_reference=100)
        self.assertEqual(near["status"], "near_reported_reference")
        self.assertEqual(near["headroom_points"], 10)
        self.assertEqual(over["status"], "at_or_above_reported_reference")
        self.assertEqual(over["headroom_points"], 0)
        self.assertEqual(over["over_reference_by_points"], 5)
        self.assertIn("not a verified engine limit", over["warnings"][0])

    def test_missing_zone_point_metadata_does_not_compare_source_planes_to_reference(self):
        with tempfile.TemporaryDirectory() as temp:
            report = pipeline._geometry_zone_budget_report(
                {"brushes": 500, "planes": 1_000_000}, [Path(temp)],
                target="bo7", zone_point_reference=100,
            )
        self.assertIsNone(report["model_zone_points"])
        self.assertEqual(report["status"], "point_count_unavailable")
        self.assertEqual(report["source_geometry_counts"]["planes"], 1_000_000)
        self.assertIsNone(report["headroom_points"])
        self.assertIn("not model-zone point counts", report["warnings"][0])

    def test_invalid_model_point_manifest_is_not_counted_as_zero(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._write_model_zone(root, "bad", [{"name": "unknown"}])
            self._write_model_zone(root, "valid", [{"name": "known", "verts": 3}])
            report = pipeline._geometry_zone_budget_report({}, [root], target="bo7", zone_point_reference=100)
        self.assertIsNone(report["model_zone_points"])
        self.assertEqual(report["known_partial_model_zone_points"], 3)
        self.assertEqual(report["status"], "point_count_unavailable")
        self.assertTrue(report["point_metadata_errors"])

    def test_reported_bo7_reference_does_not_apply_to_other_targets(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._write_model_zone(root, "zone", [{"verts": 99}])
            report = pipeline._geometry_zone_budget_report({}, [root], target="bo3", zone_point_reference=100)
        self.assertEqual(report["model_zone_points"], 99)
        self.assertFalse(report["reference_applicable"])
        self.assertEqual(report["status"], "reference_not_applicable_to_target")
        self.assertIsNone(report["headroom_points"])

    def test_reference_is_configurable_by_argument_and_environment(self):
        self.assertEqual(pipeline._resolve_zone_point_reference(1234), 1234)
        with mock.patch.dict("os.environ", {"BW_BO7_ZONE_POINT_REFERENCE": "2345"}):
            self.assertEqual(pipeline._resolve_zone_point_reference(), 2345)
        with self.assertRaisesRegex(ValueError, "positive integer"):
            pipeline._resolve_zone_point_reference(0)

    def test_backend_route_plan_keeps_preparation_separate_from_native_play(self):
        bo7 = pipeline._backend_route_plan("bo7")
        self.assertEqual(bo7["limited_package_route"]["backend_id"], "bo7_kronos_overlay")
        self.assertEqual(bo7["native_map_route"]["status"], "blocked")
        self.assertFalse(bo7["runtime_launch_enabled"])

        bo3 = pipeline._backend_route_plan("bo3")
        self.assertEqual(bo3["preparation_route"]["backend_id"], "bo3_t7_modtools")
        self.assertFalse(bo3["runtime_launch_enabled"])

        standalone = pipeline._backend_route_plan("standalone")
        self.assertEqual(standalone["preparation_route"]["backend_id"], "standalone_viewer_engine")
        self.assertFalse(standalone["runtime_launch_enabled"])

    def test_source_material_and_lighting_reports_run_only_from_exact_sidecars(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            map_path = root / "test_room.map"
            map_path.write_text("original map bytes stay untouched", encoding="utf-8")
            original = map_path.read_bytes()
            output = root / "output"

            missing = pipeline._prepare_source_conversion_reports(map_path, output)
            self.assertEqual(missing["material_report"]["status"], "source_sidecar_missing")
            self.assertEqual(missing["lighting_report"]["status"], "source_sidecar_missing")

            materials = map_path.with_suffix(".materials.json")
            materials.write_text(json.dumps({"materials": [{"name": "stone", "alpha_mode": "opaque"}]}),
                                 encoding="utf-8")
            map_ents = map_path.with_suffix(".map_ents")
            map_ents.write_text(
                '{ "classname" "worldspawn" "suncolor" "0.5 0.6 0.7" }\n'
                '{ "classname" "light" "origin" "1 2 3" "light" "32" }\n',
                encoding="utf-8",
            )
            report = pipeline._prepare_source_conversion_reports(map_path, output, cache_dir=root / "cache")
            self.assertEqual(report["material_report"]["status"], "offline_source_material_report_ready")
            self.assertEqual(report["lighting_report"]["status"], "offline_source_lighting_report_ready")
            self.assertFalse(report["runtime_verified"])
            self.assertFalse(json.loads(Path(report["material_report"]["report"]).read_text(encoding="utf-8"))[
                "native_bo7_verified"])
            light_report = json.loads(Path(report["lighting_report"]["report"]).read_text(encoding="utf-8"))
            self.assertEqual(light_report["light_count"], 1)
            self.assertFalse(light_report["runtime_verified"])
            self.assertEqual(map_path.read_bytes(), original)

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
                self.assertEqual(report["geometry_zone_point_budget"]["status"], "incomplete_point_metadata")
                self.assertEqual(report["geometry_zone_point_budget"]["maps_without_exact_point_counts"], 2)
                self.assertEqual([row["status"] for row in report["maps"]], ["prepared_offline"] * 2)
                self.assertEqual(report["maps"][0]["stages"]["geometry_zone_point_budget"]["source_geometry_counts"]["brushes"], 1)
                self.assertIsNone(report["maps"][0]["stages"]["geometry_zone_point_budget"]["model_zone_points"])
                self.assertEqual(report["maps"][0]["stages"]["world"]["bwr_room"]["status"],
                                 "portable_blackwing_room_package_validated_offline")
                self.assertEqual(len(report["missing_runtime_requirements"]), 1)
                self.assertEqual(copy_project.call_count, 1)
                self.assertTrue(Path(report["report_path"]).is_file())
            finally:
                for stage in reversed(stages):
                    stage.stop()

    def test_single_map_pipeline_reports_budget_without_claiming_runtime_capacity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source_map = root / "room.map"
            source_map.write_text("// source fixture", encoding="utf-8")
            out = root / "output"
            with mock.patch.object(pipeline.CC, "copy_asset", return_value={"id": "clipboard-1"}), \
                 mock.patch.object(pipeline.CC, "paste_asset", return_value={"ok": True}), \
                 mock.patch.object(pipeline, "resolve_map_dependencies", return_value={
                     "found_models": {}, "totals": {"models": 0}}), \
                 mock.patch.object(pipeline, "build_zone_package", return_value={
                     "world_summary": {"brushes": 6, "planes": 24}, "zone_source_file": "room.csv"}), \
                 mock.patch.object(pipeline, "_prepare_bwr_room_artifacts", return_value={
                     "status": "portable_blackwing_room_package_validated_offline", "runtime_verified": False}), \
                 mock.patch.object(pipeline, "compile_gameplay_contract", return_value={
                     "offline_gameplay_contract_valid": True, "warnings": [], "bo7_runtime_launchable": False}), \
                 mock.patch.object(pipeline, "validate_and_probe_runtime", return_value={
                     "native_registration_status": "blocked", "runtime_ready": False,
                     "missing_runtime_requirements": []}):
                report = pipeline.run_full_pipeline("room", source_map, out, dst_game="bo7",
                                                    zone_point_reference=1234)
        budget = report["stages"]["geometry_zone_point_budget"]
        self.assertEqual(budget["reference_points"], 1234)
        self.assertEqual(budget["status"], "point_count_unavailable")
        self.assertIsNone(budget["model_zone_points"])
        self.assertEqual(budget["source_geometry_counts"]["planes"], 24)
        self.assertFalse(budget["runtime_verified"])
        self.assertFalse(report["build_and_play_ready"])

    def test_batch_manifest_shared_roots_reach_asset_and_world_compilers(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, workspace, batch_path = self._fixture(root, ("maps/a.map",))
            shared_a, shared_b = root / "shared_models", root / "shared_textures"
            shared_a.mkdir()
            shared_b.mkdir()
            batch = json.loads(batch_path.read_text(encoding="utf-8"))
            batch["dependency_roots"] = [str(shared_a), str(source), str(shared_b), str(shared_a)]
            batch_path.write_text(json.dumps(batch), encoding="utf-8")
            stages = self._mock_stages()
            mocks = [stage.start() for stage in stages]
            try:
                with mock.patch.object(pipeline.bw_map_copy_paste, "copy_project",
                                       return_value=self._copy_report(batch_path)) as copy_project:
                    report = pipeline.run_project_pipeline(
                        "Sample", source, workspace, dependency_roots=[shared_a, shared_a])
                expected = [source.resolve(), shared_a.resolve(), shared_b.resolve()]
                self.assertEqual(mocks[0].call_args.kwargs["source_roots"], expected)
                self.assertFalse(mocks[0].call_args.kwargs["include_configured"])
                self.assertEqual(mocks[1].call_args.kwargs["search_roots"], expected)
                self.assertEqual(report["dependency_roots"], [str(shared_a.resolve()), str(shared_b.resolve())])
                self.assertEqual(copy_project.call_count, 1)
                self.assertFalse(report["native_loading_verified"])
            finally:
                for stage in reversed(stages):
                    stage.stop()

    def test_missing_manifest_dependency_root_fails_before_compilation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, workspace, batch_path = self._fixture(root, ("maps/a.map",))
            batch = json.loads(batch_path.read_text(encoding="utf-8"))
            batch["dependency_roots"] = [str(root / "missing_assets")]
            batch_path.write_text(json.dumps(batch), encoding="utf-8")
            with mock.patch.object(pipeline.bw_map_copy_paste, "copy_project",
                                   return_value=self._copy_report(batch_path)), \
                 mock.patch.object(pipeline, "compile_map_assets") as compile_assets:
                with self.assertRaisesRegex(ValueError, "batch manifest dependency root is missing"):
                    pipeline.run_project_pipeline("Sample", source, workspace)
            compile_assets.assert_not_called()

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
