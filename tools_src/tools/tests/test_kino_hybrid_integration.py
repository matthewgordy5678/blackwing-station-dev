"""Regression coverage for Antigravity's reusable Kino hybrid package integration."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import bo7_hybrid_surface as HS
import world_selector


class KinoHybridIntegrationTests(unittest.TestCase):
    def test_detailed_blueprint_is_authoritative_and_reports_summary_mismatch(self):
        report = HS.inspect_kino_blocker_pack()
        self.assertTrue(report["pack_inputs_valid"])
        self.assertEqual(report["visual_piece_count"], 47)
        self.assertEqual(report["collision_primitive_count"], 35)
        self.assertEqual(report["door_aware_waypoint_count"], 14)
        self.assertTrue(report["waypoint_graph"]["connected"])
        self.assertEqual(report["probe_model"]["triangles"], 12)
        discrepancies = {row["field"]: row for row in report["entity_budget"]["reported_summary_discrepancies"]}
        self.assertEqual(discrepancies["visual_piece_count"]["summary_value"], 54)
        self.assertEqual(discrepancies["collision_primitive_count"]["summary_value"], 42)
        self.assertEqual(report["entity_budget"]["visual_entity_headroom_from_detailed_blueprint"], 258)
        self.assertTrue(report["entity_budget"]["collision_budget_tracked_separately"])
        self.assertFalse(report["native_bo7_certified"])

    def test_texture_evidence_and_experimental_fang_carrier_remain_separate(self):
        report = HS.inspect_kino_blocker_pack()
        channels = report["texture_channels"]
        self.assertEqual(channels["color"]["reported_live_status"], "reported_live")
        self.assertEqual(channels["emissive"]["reported_live_status"], "reported_live")
        self.assertEqual(channels["normal"]["reported_live_status"], "unverified")
        self.assertEqual(channels["alpha"]["reported_live_status"], "unverified")
        fang = channels["fang_1to1_uv_strip"]
        self.assertEqual(fang["carrier"], "sat_la_fang_mp")
        self.assertEqual(fang["carrier_live_status"], "unverified")
        self.assertIsNone(fang["reported_test_note"])
        self.assertFalse(fang["independently_verified_this_build"])

    def test_host_scoped_architectural_slab_catalog_is_reusable_and_evidence_labeled(self):
        with (ROOT / "data" / "hybrid_surface" / "bo7_5map_flat_slabs_catalog.json").open(encoding="utf-8") as stream:
            catalog = json.load(stream)
        for host in catalog["maps"]:
            options = HS.architectural_slab_catalog_options(host)
            self.assertEqual(options["host_map"], host)
            self.assertGreater(options["candidate_count"], 0)
            self.assertTrue(all(not row["live_placement_verified"] for row in options["candidates"]))
        kino = HS.architectural_slab_catalog_options("zm_sat_firefly")
        slab = next(row for row in kino["candidates"] if row["model"] == "sat_zm_platform_door_metal_02")
        self.assertEqual(slab["dims_in"], [2.0, 160.0, 184.0])
        self.assertFalse(slab["material_rebinding_verified"])

    def test_one_click_package_keeps_visual_collision_navigation_and_source_independent(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "kino_package"
            result = HS.prepare_kino_hybrid_package(output, register_selector=False)
            self.assertEqual(result["manifest"]["classification"], "hybrid_bo7_host_reconstruction")
            self.assertEqual(result["manifest"]["counts"], {
                "visual_stock_carrier_placements": 47,
                "independent_collision_primitives": 35,
                "door_aware_waypoints": 14,
            })
            self.assertFalse(result["manifest"]["runtime"]["native_bo7_certified"])
            self.assertFalse(result["manifest"]["runtime"]["play_enabled"])
            self.assertTrue((output / "architectural_surfaces.json").is_file())
            self.assertTrue((output / "collision_blueprint.json").is_file())
            self.assertTrue((output / "navigation_blueprint.json").is_file())
            with zipfile.ZipFile(result["package_zip"]) as archive:
                self.assertIsNone(archive.testzip())
                names = set(archive.namelist())
                self.assertIn("collision_blueprint.json", names)
                self.assertIn("navigation_blueprint.json", names)
                self.assertIn("hybrid_package_manifest.json", names)
                self.assertIn("LIVE_TEST_HANDOFF.md", names)
                handoff = archive.read("LIVE_TEST_HANDOFF.md").decode("utf-8")
                self.assertIn("Coordinate a live-test slot with Claude and Kilo", handoff)
                self.assertIn("not installed, compiled, launched, or verified in-game", handoff)
                self.assertIn("textures/01_color_kino_brick_c.png", names)
                self.assertIn("source/kino_spawn_room_bwbm_gsc_snippet.gsc", names)
                packaged_manifest = json.loads(archive.read("hybrid_package_manifest.json"))
                self.assertFalse(packaged_manifest["runtime"]["play_enabled"])
                collision = json.loads(archive.read("collision_blueprint.json"))
                self.assertEqual(collision["primitive_count"], 35)
                self.assertTrue(collision["independent_from_visual_geometry"])

    def test_selector_registration_is_idempotent_and_never_enables_play(self):
        entry = {
            "id": "kino", "name": "Kino der Toten", "lat": 52.5, "lon": 13.4,
            "world": "Earth", "selector": "earth", "registration_kind": "hybrid_bo7_carrier_map",
            "host_map": "zm_sat_firefly", "playable": False, "native_loading_verified": False,
        }
        with tempfile.TemporaryDirectory() as temp:
            registry = Path(temp) / "catalog.json"
            HS.register_hybrid_selector_entry(entry, registry)
            HS.register_hybrid_selector_entry(dict(entry, package_path="new-package.zip"), registry)
            document = json.loads(registry.read_text(encoding="utf-8"))
            self.assertEqual(len(document["maps"]), 1)
            self.assertEqual(document["maps"][0]["package_path"], "new-package.zip")
            self.assertFalse(document["maps"][0]["playable"])
            self.assertFalse(document["maps"][0]["native_loading_verified"])
            self.assertFalse(document["maps"][0]["launch_modes"]["host_map"]["available"])

    def test_hybrid_kino_updates_default_globe_row_without_duplicate_or_losing_art(self):
        base = [dict(row) for row in world_selector.DEFAULT]
        base_kino = next(row for row in base if row["id"] == "kino")
        base_kino["artwork_path"] = "existing-kino-card.png"
        merged = world_selector.merge_custom_maps(base, [{
            "id": "kino", "name": "Kino der Toten", "lat": 52.5, "lon": 13.4,
            "world": "Earth", "registration_kind": "hybrid_bo7_carrier_map",
            "hybrid_host_map": "zm_sat_firefly", "package_path": "kino_hybrid_package.zip",
            "playable": True, "native_loading_verified": True,
        }])
        self.assertEqual(len(merged), len(base))
        kino = next(row for row in merged if row["id"] == "kino")
        self.assertEqual(kino["artwork_path"], "existing-kino-card.png")
        self.assertEqual(kino["package_path"], "kino_hybrid_package.zip")
        self.assertEqual(kino["hybrid_host_map"], "zm_sat_firefly")
        self.assertFalse(kino["playable"])
        self.assertFalse(kino["native_loading_verified"])

    def test_registered_guis_bundle_the_shared_builder_and_inputs(self):
        expected_data = {
            r"data\hybrid_surface\bo7_5map_flat_slabs_catalog.json",
            r"data\hybrid_surface\kino_resolution_pack\source\kino_spawn_room_bo7_blueprint.json",
            r"data\world_selector_hybrid_maps.json",
        }
        for registry_name in ("map_maker", "cross_porter", "blackwing_client_builder", "cod_clipboard"):
            registry = json.loads((ROOT / "tools" / "registry" / f"{registry_name}.json").read_text(encoding="utf-8-sig"))
            with self.subTest(registry=registry_name):
                self.assertIn("tools\\bo7_hybrid_surface.py", registry.get("helpers", []))
                self.assertTrue(expected_data.issubset(set(registry.get("data_files", []))))


if __name__ == "__main__":
    unittest.main()
