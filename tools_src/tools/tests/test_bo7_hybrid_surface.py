"""Focused tests for the verified camo-on-stock-world-weapon preparation path."""
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bo7_hybrid_surface as HS  # noqa: E402
from PIL import Image  # noqa: E402
from bo7_native.modular_room_adapter import MapCoordinateTransform  # noqa: E402


class HybridSurfaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.source = os.path.join(self.tmp.name, "zm_mus_mus1_main_2_c.png")
        Image.new("RGB", (128, 128), (220, 100, 40)).save(self.source)
        self.out = os.path.join(self.tmp.name, "package")

    def tearDown(self):
        self.tmp.cleanup()

    def test_hybrid_overlay_uses_map_makers_canonical_coordinate_transform(self):
        project = {
            "anchor_bo3": [10, 20, 30], "anchor_bo7": [100, 200, 300], "yaw": 90,
            "coordinate_transform": {"position_offset": [1, 2, 3], "unit_scale": 2.0,
                                      "source_unit": "cm", "target_unit": "host_unit"},
            "import": {"units": "cm"},
        }
        document = HS._shared_project_coordinate_transform(project, source_map="fixture.map")
        transform = MapCoordinateTransform.from_dict(document)
        self.assertEqual(document["schema"], "blackwing.map-coordinate-transform/1")
        self.assertEqual(document["runtime_anchor_source"], "explicit map project host anchor")
        self.assertEqual(document["runtime_rotation_source"], "map project yaw")
        self.assertEqual(document["source_unit"], "cm")
        self.assertEqual(document["target_unit"], "host_unit")
        self.assertTrue(document["host_anchor_is_reference_only"])
        self.assertFalse(document["runtime_verified"])
        for actual, expected in zip(transform.transform_point((11, 22, 30)), (97, 204, 303)):
            self.assertAlmostEqual(actual, expected)

    def test_known_and_unknown_texture_matching_are_distinguished(self):
        known = HS.suggest_camo("zm_mus_mus1_main_2_c.png")
        self.assertEqual(known["status"], "texture_name_match_from_live_fixture")
        self.assertEqual(known["camo"], "sat_camo_base_05_zm")
        self.assertFalse(known["live_fixture_content_verified"], "a filename alone is not source-fidelity evidence")
        self.assertFalse(known["geometry_is_original_bo3"])
        unknown = HS.suggest_camo("some_new_wall_texture.png")
        self.assertEqual(unknown["status"], "candidate_not_live_verified")
        self.assertIsNone(unknown["camo"])

    def test_builds_exact_verified_slots_and_hybrid_disclaimer(self):
        report = HS.prepare_package(self.source, self.out, carrier_count=24, carrier_id=HS.DEFAULT_VERIFIED_CARRIER)
        camo = os.path.join(self.out, "Assets", "Camos", "bw_hybrid_mustafar", "sat_camo_base_05_zm")
        self.assertEqual(set(os.listdir(camo)), {*("%d.png" % i for i in range(7)), *("%d.png" % i for i in range(21, 28))})
        with Image.open(os.path.join(camo, "0.png")) as im:
            self.assertEqual(im.size, (512, 512))
            self.assertEqual(im.getpixel((20, 20)), (220, 100, 40, 255))
        with Image.open(os.path.join(camo, "21.png")) as im:
            self.assertEqual(im.getpixel((20, 20)), (11, 5, 2, 255))
        with Image.open(os.path.join(camo, "22.png")) as im:
            self.assertEqual(im.getpixel((20, 20)), (0, 0, 0, 255))
        self.assertFalse(report["source"]["live_fixture_match"], "same filename with different pixels must not be marked live verified")
        self.assertEqual(report["hybrid_fixture"]["carrier_count"], 24)
        self.assertEqual(report["hybrid_fixture"]["wall_carriers"], 16)
        self.assertEqual(report["hybrid_fixture"]["floor_strip_carriers"], 8)
        self.assertFalse(report["original_bo3_geometry"])
        self.assertFalse(report["hybrid_fixture"]["zombie_movement_and_combat_verified"])
        self.assertFalse(report["package_is_installed"])
        self.assertEqual(report["carrier"]["profile_id"], "ak27_baseline")
        self.assertEqual(report["carrier"]["dimension_status"], "layout_estimate")
        self.assertTrue(report["carrier"]["estimated_dimensions_only"])
        self.assertFalse(report["carrier"]["silent_fallback"])
        self.assertFalse(report["texture_slot_assignments"]["distinct_slot_variation_live_verified"])
        self.assertEqual(report["performance_budget"]["safety_cap"], 32)
        self.assertTrue(os.path.isfile(os.path.join(self.out, "carrier_coverage_preview.png")))
        with open(os.path.join(self.out, "scripts", "zm_bw_hybrid_bw_hybrid_mustafar.gsc"), encoding="utf-8") as fh:
            script = fh.read()
        self.assertIn("function_2535619d314c1099", script)
        self.assertIn("clonebrushmodeltoscriptmodel", script)
        self.assertIn("createnavobstaclebybounds", script)
        self.assertNotIn("setscale", script)
        self.assertIn("bw_hybrid_surface_enable", script)
        self.assertIn("best_score > 10", script)
        self.assertIn("distance(level.bw_hs_brushes[level.bw_hs_i].angles", script)
        self.assertIn("level.gp_imp_startroom_base", script)
        self.assertIn("geo_imp_startroom_yaw", script)
        self.assertIn("bw_hybrid_surface_world", script)
        self.assertNotIn("level.bw_hs_p.origin", script)
        self.assertNotIn("level.bw_hs_p.angles", script)
        validation = HS.validate_package(self.out)
        self.assertTrue(validation["valid"], validation["errors"])
        self.assertFalse(validation["runtime_verified"])
        self.assertFalse(validation["package_is_installed"])
        self.assertTrue(validation["checks"]["no_player_relative_anchor"])
        self.assertTrue(validation["checks"]["carrier_coordinates_share_anchor"])
        self.assertTrue(validation["checks"]["coordinate_transform_contract"])

    def test_validator_detects_corrupt_texture_and_script(self):
        HS.prepare_package(self.source, self.out, carrier_count=8, carrier_id=HS.DEFAULT_VERIFIED_CARRIER)
        camo = os.path.join(self.out, "Assets", "Camos", "bw_hybrid_mustafar", "sat_camo_base_05_zm")
        with open(os.path.join(camo, "2.png"), "ab") as fh:
            fh.write(b"corruption")
        report = HS.validate_package(self.out)
        self.assertFalse(report["valid"])
        self.assertTrue(any("slot hash mismatch: 2.png" in error for error in report["errors"]))

    def test_validator_detects_path_escape(self):
        HS.prepare_package(self.source, self.out, carrier_count=8, carrier_id=HS.DEFAULT_VERIFIED_CARRIER)
        path = os.path.join(self.out, "hybrid_manifest.json")
        with open(path, encoding="utf-8") as fh:
            manifest = json.load(fh)
        manifest["files"]["script"] = "../outside.gsc"
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(manifest, fh)
        report = HS.validate_package(self.out)
        self.assertFalse(report["valid"])
        self.assertIn("manifest file path escapes package or is missing", report["errors"])

    def test_caps_carriers_and_refuses_overwrite(self):
        with self.assertRaises(ValueError):
            HS.prepare_package(self.source, self.out, carrier_count=33, carrier_id=HS.DEFAULT_VERIFIED_CARRIER)
        HS.prepare_package(self.source, self.out, carrier_id=HS.DEFAULT_VERIFIED_CARRIER)
        with self.assertRaises(FileExistsError):
            HS.prepare_package(self.source, self.out, carrier_id=HS.DEFAULT_VERIFIED_CARRIER)

    def test_directory_scan_reports_exact_matches_and_unverified_candidates(self):
        folder = os.path.join(self.tmp.name, "textures")
        os.makedirs(folder)
        Image.new("RGB", (8, 8), (1, 2, 3)).save(os.path.join(folder, "zm_mus_mus1_main_2_c.png"))
        Image.new("RGB", (8, 8), (3, 2, 1)).save(os.path.join(folder, "custom_wall_x.png"))
        report = HS.scan_texture_directory(folder)
        self.assertEqual(report["scanned_count"], 2)
        self.assertEqual(report["exact_live_fixture_name_matches"], 0)
        self.assertEqual(report["filename_only_candidates"], 1)
        self.assertIn("do not rebind a BO7 world material", report["warning"])
        self.assertEqual([r["status"] for r in report["rows"]], [
            "candidate_not_live_verified", "texture_name_match_from_live_fixture"])
        original = dict(HS.VERIFIED_TEXTURES["zm_mus_mus1_main_2_c.png"])
        original["sha256"] = HS.sha256_file(os.path.join(folder, "zm_mus_mus1_main_2_c.png"))
        with patch.dict(HS.VERIFIED_TEXTURES, {"zm_mus_mus1_main_2_c.png": original}):
            exact = HS.scan_texture_directory(folder)
        self.assertEqual(exact["exact_live_fixture_name_matches"], 1)
        self.assertEqual(exact["filename_only_candidates"], 0)

    def test_limits_glow_and_lifetime_to_testable_ranges(self):
        with self.assertRaises(ValueError):
            HS.prepare_package(self.source, self.out, glow_pct=35, carrier_id=HS.DEFAULT_VERIFIED_CARRIER)
        with self.assertRaises(ValueError):
            HS.prepare_package(self.source, self.out, lifetime_seconds=10, carrier_id=HS.DEFAULT_VERIFIED_CARRIER)

    def test_weapon_id_alias_is_fixed_and_unknown_never_falls_back(self):
        fixed, alias_used = HS.PACK.resolve_weapon_identifier("sat_lm_hades")
        self.assertEqual(fixed, "sat_lm_hades_mp")
        self.assertTrue(alias_used)
        with self.assertRaisesRegex(ValueError, "no AK-27 fallback"):
            HS.PACK.resolve_weapon_identifier("sat_lm_missing")
        with self.assertRaisesRegex(ValueError, "no AK-27 fallback"):
            HS.resolve_carrier("sat_lm_missing")
        with self.assertRaisesRegex(ValueError, "explicitly allow"):
            HS.resolve_carrier("lmg_hades")
        candidate = HS.resolve_carrier("sat_lm_hades_mp", allow_experimental=True)
        self.assertEqual(candidate["weapon_string"], "sat_lm_hades_mp")
        self.assertFalse(candidate["live_verified"])

    def test_flat_catalog_keeps_estimates_and_parent_scaling_disabled(self):
        options = {row["id"]: row for row in HS.carrier_options()}
        self.assertTrue(options["ak27_baseline"]["live_verified"])
        self.assertEqual(options["ak27_baseline"]["dimension_status"], "layout_estimate")
        self.assertFalse(options["launcher_fang"]["live_verified"])
        self.assertFalse(options["launcher_fang"]["production_enabled"])
        self.assertTrue(options["linkto_scaled_4x_lmg"]["parent_scaling"])
        self.assertFalse(options["linkto_scaled_4x_lmg"]["buildable"])
        self.assertFalse(options["turret_camo_carrier"]["buildable"])
        with self.assertRaisesRegex(ValueError, "parent scaling remains disabled"):
            HS.resolve_carrier("linkto_scaled_4x_lmg", allow_experimental=True)

    def test_optimizer_packs_doorway_and_respects_32_cap(self):
        plan = HS.plan_doorway(120, 96, 48, 80, "launcher_fang", allow_experimental=True)
        self.assertEqual(plan["estimated_minimum_objects"], 28)
        self.assertTrue(plan["fits_safety_cap"])
        self.assertFalse(plan["runtime_verified"])
        self.assertEqual(plan["dimension_status"], "estimated_from_catalog")
        self.assertEqual(set(plan["parts"]), {"left_jamb", "right_jamb", "top_lintel"})
        preview = os.path.join(self.tmp.name, "doorway.png")
        HS.render_doorway_preview(plan, preview)
        self.assertTrue(os.path.isfile(preview))
        verified_plan = HS.plan_doorway(120, 96, 48, 80, "ak27_baseline")
        self.assertEqual(verified_plan["estimated_minimum_objects"], 126)
        self.assertFalse(verified_plan["fits_safety_cap"])
        self.assertEqual(verified_plan["safety_cap"], 32)
        self.assertTrue(all("bounds_in" in placement for placement in verified_plan["placements"]))

    def test_automatic_minimum_coverage_does_not_exceed_cap_or_hide_estimates(self):
        surfaces = [{"name": "wall", "width_in": 100, "height_in": 65},
                    {"name": "floor", "width_in": 100, "height_in": 45}]
        plan = HS.plan_surface_coverage(surfaces, "auto")
        self.assertIsNone(plan["selected"])
        self.assertEqual(plan["recommended"], "ak27_baseline")
        self.assertEqual(plan["estimated_count"], 172)
        self.assertEqual(plan["status"], "no_profile_fits_hard_cap")
        self.assertEqual(plan["safety_cap"], 32)

    def test_distinct_multi_surface_slots_are_packaged_but_unverified(self):
        second = os.path.join(self.tmp.name, "second.png")
        Image.new("RGB", (64, 64), (2, 200, 10)).save(second)
        report = HS.prepare_package(self.source, self.out, carrier_id="ak27_baseline",
                                    carrier_count=8, surface_slots={1: second})
        camo = os.path.join(self.out, "Assets", "Camos", "bw_hybrid_mustafar", "sat_camo_base_05_zm")
        with Image.open(os.path.join(camo, "1.png")) as im:
            self.assertEqual(im.getpixel((20, 20)), (2, 200, 10, 255))
        with Image.open(os.path.join(camo, "0.png")) as im:
            self.assertEqual(im.getpixel((20, 20)), (220, 100, 40, 255))
        self.assertEqual(report["texture_slot_assignments"]["base_color_slots"]["1"]["sha256"],
                         HS.sha256_file(second))
        self.assertFalse(report["texture_slot_assignments"]["distinct_slot_variation_live_verified"])
        self.assertTrue(HS.validate_package(self.out)["valid"])

    def test_experimental_carrier_package_never_reports_live_success(self):
        report = HS.prepare_package(self.source, self.out, carrier_id="sat_lm_hades",
                                    allow_experimental=True, carrier_count=4)
        self.assertEqual(report["carrier"]["weapon_string"], "sat_lm_hades_mp")
        # The catalog stores the corrected exact ID. Legacy aliases are tested
        # separately and must not trigger a fallback during package creation.
        self.assertFalse(report["carrier"]["identifier_alias_corrected"])
        self.assertEqual(report["runtime_method"]["status"], "experimental_carrier_requires_live_test")
        self.assertFalse(report["runtime_method"]["status"].startswith("verified"))
        with open(os.path.join(self.out, "scripts", "zm_bw_hybrid_bw_hybrid_mustafar.gsc"), encoding="utf-8") as fh:
            script = fh.read()
        self.assertIn('makeweaponfromstring("sat_lm_hades_mp")', script)
        self.assertIn("no AK-27 fallback applied", script)

    def test_user_configured_profiles_remain_experimental(self):
        config = os.path.join(self.tmp.name, "profiles.json")
        with open(config, "w", encoding="utf-8") as fh:
            json.dump({"schema": "blackwing.hybrid-carrier-profiles/1", "profiles": [{
                "profile_id": "custom_test_launcher", "weapon_string": "sat_la_fang_mp",
                "display_name": "Test launcher", "tile_length_in": 40, "tile_height_in": 8,
                "overlap_margin_in": 0.5, "carrier_kind": "launcher",
                "verified_live": True, "production_enabled": True,
            }]}, fh)
        profile = HS.PACK.profile_by_id("custom_test_launcher", config)
        self.assertFalse(profile.verified_live)
        self.assertFalse(profile.production_enabled)
        self.assertEqual(profile.dimension_status, "user_estimate")
        missing = HS.PACK.all_profiles(os.path.join(self.tmp.name, "missing.json"))
        self.assertTrue(any(profile.profile_id == "ak27_baseline" for profile in missing))

    def test_wall_and_floor_can_have_separate_packaged_material_assignments(self):
        floor = os.path.join(self.tmp.name, "mustafar_floor.png")
        Image.new("RGB", (256, 128), (25, 160, 20)).save(floor)
        report = HS.prepare_package(
            self.source, self.out, carrier_id="ak27_baseline", carrier_count=8,
            surface_materials={"floor": {"texture_path": floor, "camo_name": "bw_floor_test"}})
        assignments = report["texture_slot_assignments"]["surface_materials"]
        self.assertEqual(assignments["wall"]["camo_name"], "sat_camo_base_05_zm")
        self.assertEqual(assignments["floor"]["camo_name"], "bw_floor_test")
        self.assertFalse(report["texture_slot_assignments"]["multiple_surface_camo_application_live_verified"])
        self.assertTrue(HS.validate_package(self.out)["valid"])
        with open(os.path.join(self.out, "scripts", "zm_bw_hybrid_bw_hybrid_mustafar.gsc"), encoding="utf-8") as script_file:
            script = script_file.read()
        self.assertIn('withcamo("bw_floor_test")', script)
        self.assertIn("no AK-27 fallback applied", script)

    def test_texture_alignment_modes_are_recorded_and_uv_stays_unverified(self):
        report = HS.prepare_package(self.source, self.out, carrier_id="ak27_baseline",
                                    carrier_count=4, texture_alignment="stretch")
        self.assertEqual(report["source"]["adaptation"].split(" ")[0], "stretch")
        self.assertEqual(report["texture_slot_assignments"]["texture_alignment"], "stretch")
        self.assertFalse(report["texture_slot_assignments"]["uv_alignment_live_verified"])
        self.assertTrue(HS.validate_package(self.out)["valid"])
        with self.assertRaises(ValueError):
            HS.prepare_package(self.source, os.path.join(self.tmp.name, "bad_alignment"),
                               carrier_id="ak27_baseline", texture_alignment="tile")

    def test_mustafar_acceptance_bundle_preserves_function_warnings_and_runtime_gates(self):
        report = HS.prepare_package(self.source, self.out, carrier_id="ak27_baseline",
                                    carrier_count=24, startroom_variant="imp_mustafar_start_zm_sat_firefly")
        files = HS.write_mustafar_live_acceptance(self.out, report)
        self.assertTrue(os.path.isfile(files["acceptance_plan"]))
        self.assertTrue(os.path.isfile(files["reference_audit"]))
        self.assertTrue(os.path.isfile(files["compiler_report"]))
        with open(files["compiler_report"], encoding="utf-8") as fh:
            compile_report = json.load(fh)
        self.assertIn(compile_report["status"], ("syntax_compiled", "skipped"))
        self.assertFalse(compile_report["runtime_verified"])
        with open(files["reference_audit"], encoding="utf-8") as fh:
            audit = json.load(fh)
        self.assertFalse(audit["runtime_verified"])
        self.assertEqual(audit["evidence"]["function_2535619d314c1099"]["argument_count"], 3)
        self.assertEqual(audit["evidence"]["dontinterpolate"]["argument_count"], 0)
        with open(files["acceptance_plan"], encoding="utf-8") as fh:
            plan = fh.read()
        self.assertIn("original Mustafar", plan)
        self.assertIn("remain unverified", plan.lower())
        self.assertIn("no dynamic door rows", plan.lower())
        self.assertIn("blackwing.map-coordinate-transform/1", plan)
        self.assertIn("not testable from this fixture", plan)
        self.assertIn("function_2535619d314c1099(weapon_with_camo, origin, angles)", plan)
        self.assertIn("entity dontinterpolate()", plan)
        self.assertIn("fixed package anchor", plan)
        self.assertIn("dynamic/player position", plan)
        self.assertIn("not imported by this texture-overlay package", json.dumps(report))

    def test_carrier_source_and_reference_coordinates_share_explicit_map_anchor(self):
        transform = {
            "schema": "blackwing.map-coordinate-transform/1",
            "source_origin": [10, 20, 30], "host_anchor": [100, 200, 300],
            "position_offset": [1, 2, 3], "yaw_degrees": 90, "unit_scale": 1,
            "source_unit": "in", "target_unit": "game_unit",
            "runtime_anchor_source": "level.gp_imp_startroom_base",
            "runtime_rotation_source": "geo_imp_startroom_yaw",
            "host_anchor_is_reference_only": True,
        }
        report = HS.prepare_package(self.source, self.out, carrier_id="ak27_baseline",
                                    carrier_count=4, startroom_variant="imp_mustafar_start_zm_sat_firefly",
                                    map_transform=transform)
        first = report["carrier_placements"][0]
        self.assertEqual(first["source_position"], [140.0, 57.5, 48.0])
        self.assertAlmostEqual(first["host_reference_position_at_project_yaw"][0], 63.5)
        self.assertAlmostEqual(first["host_reference_position_at_project_yaw"][1], 332.0)
        self.assertAlmostEqual(first["host_reference_position_at_project_yaw"][2], 321.0)
        self.assertEqual(report["coordinate_transform"]["source_origin"], [10.0, 20.0, 30.0])
        self.assertEqual(report["coordinate_transform"]["runtime_anchor_source"], "level.gp_imp_startroom_base")
        with open(os.path.join(self.out, "scripts", "zm_bw_hybrid_bw_hybrid_mustafar.gsc"), encoding="utf-8") as stream:
            script = stream.read()
        self.assertIn("source origin (10 20 30) in", script)
        self.assertNotIn("level.bw_hs_p.origin", script)
        self.assertIn("distance(level.gp_imp_startroom_base, (100, 200, 300)) > 1.0", script)
        self.assertIn("dynamic/player anchor rejected", script)
        self.assertIn('abs(float(getdvar("geo_imp_startroom_yaw", "0")) - 90) > 0.01', script)
        self.assertIn("level.bw_hs_home = level.gp_imp_startroom_base + (1, 2, 3);", script)
        self.assertIn("level.bw_hs_dx = 130 * 1;", script)
        self.assertTrue(report["coordinate_transform"]["runtime_anchor_guard"]["rejects_dynamic_or_player_relative_anchor"])
        self.assertTrue(HS.validate_package(self.out)["valid"])

    def test_packing_preview_uses_rectangle_footprints_not_point_markers(self):
        plan = HS.plan_surface_coverage([{"name": "wall", "width_in": 25, "height_in": 2.6}], "ak27_baseline")
        placement = plan["plan"]["placements"][0]
        self.assertEqual(placement["bounds_in"], [0.0, 0.0, 25.0, 2.6])


if __name__ == "__main__":
    unittest.main()
