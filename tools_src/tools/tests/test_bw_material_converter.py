"""Focused tests for source-evidenced offline material conversion."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import bw_material_converter as MC  # noqa: E402


class MaterialEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="bw_material_converter_")
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def rgba(self, name, alpha):
        pixels = np.zeros((8, 8, 4), dtype=np.uint8)
        pixels[..., :3] = (100, 150, 200)
        pixels[..., 3] = alpha
        path = self.root / name
        Image.fromarray(pixels, "RGBA").save(path)
        return name

    def rgb(self, name):
        path = self.root / name
        Image.new("RGB", (8, 8), (80, 90, 100)).save(path)
        return name

    def test_cutout_foliage_uses_explicit_source_alpha_and_threshold(self):
        albedo = self.rgba("leaves.png", np.where(np.indices((8, 8))[0] < 4, 0, 255).astype("uint8"))
        result = MC.classify_material({
            "name": "ivy_leaf_cards",
            "alpha": "cutout",
            "alpha_cutoff": 0.37,
            "albedo": {"path": albedo},
        }, self.root)

        self.assertEqual(result["category"], "ALPHA_TEST_FOLIAGE")
        self.assertEqual(result["alpha_mode"], "MASK")
        self.assertEqual(result["source_alpha_mode"], "MASK")
        self.assertIn("resolved_albedo_alpha_channel", result["source_alpha_evidence"])
        self.assertEqual(result["godot_material_plan"]["status"], "offline_mapping_ready_not_runtime_verified")
        props = result["godot_material_plan"]["properties"]
        self.assertEqual(props["transparency"], "alpha_scissor")
        self.assertEqual(props["alpha_scissor_threshold"], 0.37)
        self.assertEqual(props["albedo_texture"], "leaves.png")
        self.assertFalse(result["native_bo7_verified"] if "native_bo7_verified" in result else False)
        self.assertTrue(result["bo7_support"].startswith("blocked_"))

    def test_glass_needs_source_blend_semantics(self):
        glass = self.rgba("glass.png", np.full((8, 8), 140, dtype="uint8"))
        untyped = MC.classify_material({"name": "station_glass_window", "albedo": {"path": glass}}, self.root)
        self.assertEqual(untyped["category"], "ALPHA_SEMANTICS_UNRESOLVED")
        self.assertEqual(untyped["alpha_mode"], "UNSPECIFIED")
        self.assertEqual(untyped["source_alpha_mode"], "UNSPECIFIED")
        self.assertNotIn("transparency", untyped["godot_material_plan"]["properties"])
        self.assertEqual(untyped["godot_material_plan"]["status"], "blocked_source_alpha_mode_unspecified")

        typed = MC.classify_material({"name": "station_glass_window", "alpha_mode": "blend",
                                      "albedo": {"path": glass}}, self.root)
        self.assertEqual(typed["category"], "TRANSPARENT_GLASS")
        self.assertEqual(typed["godot_material_plan"]["properties"]["transparency"], "alpha")
        self.assertTrue(typed["godot_support"].startswith("OFFLINE_MAPPING_ONLY"))

    def test_name_only_glass_or_foliage_does_not_enable_alpha(self):
        for name, expected_hint in (("glass_window", "TRANSPARENT_GLASS"),
                                    ("tree_leaf", "ALPHA_TEST_FOLIAGE")):
            with self.subTest(name=name):
                row = MC.classify_material({"name": name})
                self.assertEqual(row["category_hint_from_name_only"], expected_hint)
                self.assertEqual(row["source_alpha_mode"], "UNSPECIFIED")
                self.assertNotIn("transparency", row["godot_material_plan"]["properties"])
                self.assertEqual(row["godot_material_plan"]["status"], "blocked_source_material_semantics_unverified")

    def test_emissive_texture_is_preserved_without_inventing_strength(self):
        albedo = self.rgb("lava.png")
        emissive = self.rgb("lava_emit.png")
        row = MC.classify_material({"name": "lava_surface", "albedo": {"path": albedo},
                                    "emissive": {"path": emissive}}, self.root)
        props = row["godot_material_plan"]["properties"]
        self.assertEqual(row["category"], "EMISSIVE_GLOW")
        self.assertTrue(props["emission_enabled"])
        self.assertEqual(props["emission_texture"], "lava_emit.png")
        self.assertNotIn("emission_energy_multiplier", props)
        self.assertEqual(row["emissive_status"], "source_emissive_map_resolved")
        self.assertEqual(row["bo7_support"], "blocked_no_verified_custom_bo7_material_registration")

    def test_smoke_blend_preserves_alpha_but_does_not_claim_particle_conversion(self):
        albedo = self.rgba("smoke.png", np.where(np.indices((8, 8))[0] < 4, 0, 120).astype("uint8"))
        row = MC.classify_material({"name": "smoke_billboard", "alpha_mode": "blend",
                                    "albedo": {"path": albedo}}, self.root)
        self.assertEqual(row["alpha_mode"], "BLEND")
        self.assertEqual(row["godot_material_plan"]["properties"]["transparency"], "alpha")
        self.assertEqual(row["effect_conversion_requirements"]["family_hint"], "SMOKE_PARTICLE")
        self.assertEqual(row["effect_conversion_requirements"]["particle_behavior"],
                         "not_converted_requires_source_effect_system_data")
        self.assertEqual(row["effect_conversion_requirements"]["bo7_runtime_status"],
                         "blocked_no_verified_effect_registration")

    def test_film_and_scrolling_texture_hints_report_unconverted_behavior(self):
        albedo = self.rgb("screen.png")
        film = MC.classify_material({"name": "projector_film_screen", "albedo": {"path": albedo}}, self.root)
        self.assertEqual(film["category"], "NON_SOLID_CANDIDATE_UNVERIFIED")
        self.assertEqual(film["effect_conversion_requirements"]["family_hint"], "FILM_SCREEN")
        self.assertEqual(film["effect_conversion_requirements"]["film_reel_playback"],
                         "not_converted_requires_source_sequence_or_playback_data")

        scrolling = MC.classify_material({"name": "wall_scroll_pan", "albedo": {"path": albedo}}, self.root)
        self.assertEqual(scrolling["category_hint_from_name_only"], "ANIMATED_SCROLL")
        self.assertEqual(scrolling["effect_conversion_requirements"]["time_varying_uv_or_frame_animation"],
                         "not_converted_no_verified_sidecar_fields")

    def test_alpha_and_emission_can_coexist_without_dropping_either(self):
        albedo = self.rgba("sign.png", np.where(np.indices((8, 8))[0] < 4, 0, 255).astype("uint8"))
        emissive = self.rgb("sign_emit.png")
        row = MC.classify_material({"name": "neon_sign", "alpha": "cutout", "alpha_cutoff": 0.4,
                                    "albedo": {"path": albedo}, "emissive": {"path": emissive},
                                    "emission_strength": 2.5}, self.root)
        props = row["godot_material_plan"]["properties"]
        self.assertEqual(props["transparency"], "alpha_scissor")
        self.assertEqual(props["alpha_scissor_threshold"], 0.4)
        self.assertTrue(props["emission_enabled"])
        self.assertEqual(props["emission_texture"], "sign_emit.png")
        self.assertEqual(props["emission_energy_multiplier"], 2.5)
        self.assertEqual(set(row["features_prepared"]), {"alpha_test", "emissive"})

    def test_missing_alpha_texture_blocks_the_target_plan(self):
        row = MC.classify_material({"name": "leaf", "alpha": "cutout", "alpha_cutoff": 0.5,
                                    "albedo": {"path": "missing.png"}}, self.root)
        self.assertEqual(row["godot_material_plan"]["status"], "blocked_missing_alpha_source_or_semantics")
        self.assertNotIn("transparency", row["godot_material_plan"]["properties"])
        self.assertEqual(row["unresolved_texture_channels"], ["albedo"])

    def test_file_conversion_is_atomic_portable_and_keeps_blocker_status(self):
        albedo = self.rgba("glass.png", np.full((8, 8), 120, dtype="uint8"))
        source = self.root / "map.materials.json"
        source.write_text(json.dumps({"materials": [
            {"name": "glass", "alpha": "blend", "albedo": {"path": albedo}}, "bad-row"
        ]}), encoding="utf-8")
        output = self.root / "result" / "materials_report.json"
        summary = MC.convert_materials_file(str(source), str(output))
        report = json.loads(output.read_text(encoding="utf-8"))

        self.assertEqual(summary["total_materials"], 1)
        self.assertEqual(report["schema"], "blackwing.universal-material-conversion/2")
        self.assertEqual(report["skipped_rows"], [{"index": 1, "reason": "row_is_not_an_object"}])
        self.assertEqual(report["materials"][0]["source_textures"]["albedo"]["source_path"], "glass.png")
        self.assertFalse(report["native_bo7_verified"])
        self.assertEqual(report["bo7_runtime_status"], "blocked_no_verified_custom_bo7_material_registration")


if __name__ == "__main__":
    unittest.main(verbosity=2)
