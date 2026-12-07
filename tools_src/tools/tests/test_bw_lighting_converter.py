"""Focused offline tests for source-evidenced lighting extraction."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT = Path(r"C:\BO7 Kronos\blackwing_bo7_prototype")
TOOLS = PROJECT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import bw_lighting_converter as converter  # noqa: E402


class LightingConverterTests(unittest.TestCase):
    def convert_fixture(self, source_text: str):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        source = root / "source.map_ents"
        output = root / "report.json"
        source.write_text(source_text, encoding="utf-8")
        result = converter.convert_lighting_from_map_ents(str(source), str(output))
        return result, json.loads(output.read_text(encoding="utf-8")), output

    def test_preserves_light_source_values_and_labels_intensity_curve_unverified(self):
        result, report, _ = self.convert_fixture('''
        { "classname" "worldspawn" "sunlight" "0.7" "fog_color" "0.2 0.3 0.4" }
        { "classname" "light" "origin" "1 2 3" "_color" "0.8 0.4 0.2"
          "light" "640" "radius" "256" "targetname" "lamp_a" }
        ''')
        self.assertEqual(result["light_count"], 1)
        light = report["lights"][0]
        self.assertEqual(light["origin_xyz"], [1.0, 2.0, 3.0])
        self.assertEqual(light["color_source_rgb"], [0.8, 0.4, 0.2])
        self.assertEqual(light["bo3_intensity"], 640.0)
        self.assertEqual(light["intensity_source_key"], "light")
        self.assertEqual(light["radius_in"], 256.0)
        self.assertEqual(light["intensity_mapping_status"], "heuristic_unverified_not_live_calibrated")
        self.assertEqual(report["fog_source_values"], {"fog_color": "0.2 0.3 0.4"})
        self.assertEqual(report["worldspawn_defaults_applied"], ["suncolor", "sundirection", "ambient"])
        self.assertFalse(report["runtime_verified"])

    def test_malformed_and_non_finite_light_values_are_reported_without_crashing(self):
        _result, report, _ = self.convert_fixture('''
        { "classname" "light_spot" "origin" "nan 0 0" "_color" "1 0" "intensity" "bad" }
        ''')
        self.assertEqual(report["light_count"], 1)
        light = report["lights"][0]
        self.assertIsNone(light["origin_xyz"])
        self.assertIsNone(light["color_rgb"])
        self.assertIsNone(light["bo3_intensity"])
        statuses = {row["status"] for row in report["warnings"]}
        self.assertIn("non_finite_source", statuses)
        self.assertIn("invalid_vector_source", statuses)
        self.assertIn("invalid_numeric_source", statuses)

    def test_environment_and_fog_entities_are_preserved_but_not_claimed_converted(self):
        _result, report, _ = self.convert_fixture('''
        { "classname" "worldspawn" "fog_start" "128" "fog_end" "2048" "skyname" "mustafar_sky" }
        { "classname" "env_fog_controller" "targetname" "hall_fog" "origin" "0 0 8"
          "fog_density" "0.5" }
        { "classname" "fx_smoke_volume" "origin" "4 5 6" }
        ''')
        self.assertEqual(report["fog_source_values"], {"fog_start": "128", "fog_end": "2048"})
        self.assertEqual(len(report["environment_entities"]), 2)
        self.assertTrue(all(row["converted"] is False for row in report["environment_entities"]))
        self.assertEqual(report["fog_conversion_status"], "source_preserved_not_mapped_to_runtime")
        self.assertFalse(report["baked_lighting"]["present_in_map_ents"])
        self.assertEqual(report["emissive_materials"]["status"], "requires_material_or_texture_source_input")

    def test_limits_output_to_512_lights_and_reports_truncation(self):
        source = "\n".join(
            '{ "classname" "light" "origin" "0 0 %d" "light" "1" }' % index
            for index in range(514)
        )
        _result, report, _ = self.convert_fixture(source)
        self.assertEqual(report["light_count"], 514)
        self.assertEqual(len(report["lights"]), 512)
        self.assertEqual(report["lights_truncated_count"], 2)

    def test_output_can_be_written_to_relative_filename_without_empty_parent_error(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.map_ents"
            source.write_text('{ "classname" "worldspawn" }', encoding="utf-8")
            previous = Path.cwd()
            try:
                import os
                os.chdir(root)
                result = converter.convert_lighting_from_map_ents(str(source), "report.json")
                self.assertTrue((root / "report.json").is_file())
                self.assertFalse(result["runtime_verified"])
            finally:
                os.chdir(previous)

    def test_refuses_to_overwrite_source_map_ents(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source.map_ents"
            original = '{ "classname" "worldspawn" }\n'
            source.write_text(original, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "must not overwrite"):
                converter.convert_lighting_from_map_ents(str(source), str(source))
            self.assertEqual(source.read_text(encoding="utf-8"), original)

    def test_optional_cache_reuses_report_and_invalidates_on_source_change(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.map_ents"
            output = root / "report.json"
            cache_dir = root / "cache"
            source.write_text(
                '{ "classname" "light" "origin" "1 2 3" "light" "32" }\n',
                encoding="utf-8",
            )
            first = converter.convert_lighting_from_map_ents(str(source), str(output), cache_root=cache_dir)
            second = converter.convert_lighting_from_map_ents(str(source), str(output), cache_root=cache_dir)
            self.assertFalse(first["cache_hit"])
            self.assertTrue(second["cache_hit"])
            self.assertEqual(second["light_count"], 1)
            self.assertFalse(json.loads(output.read_text(encoding="utf-8"))["runtime_verified"])

            source.write_text(
                '{ "classname" "light" "origin" "1 2 3" "light" "64" }\n',
                encoding="utf-8",
            )
            third = converter.convert_lighting_from_map_ents(str(source), str(output), cache_root=cache_dir)
            self.assertFalse(third["cache_hit"])
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report["lights"][0]["bo3_intensity"], 64.0)
            self.assertFalse(third["runtime_verified"])

    def test_visual_extras_volumes_world_settings_and_fx(self):
        _r, report, _ = self.convert_fixture('''
        { "classname" "worldspawn" "lutmaterial" "luts_x" "fsi" "fog_a" }
        { "classname" "volume_exposure" "name" "v1" "origin" "0 0 0" "evmin" "5" "evmax" "9" }
        { "classname" "fx" "fxdef" "x/fx_lamp_glow" }
        { "classname" "fx" "fxdef" "x/fx_lamp_glow" }
        ''')
        self.assertEqual(report["world_settings"], {"fsi": "fog_a", "lutmaterial": "luts_x"})
        self.assertEqual(report["visual_extras"]["volumes"][0]["evmin"], "5")
        self.assertEqual(report["visual_extras"]["lamp_like_fx_definitions"], {"x/fx_lamp_glow": 2})
        self.assertFalse(report["sun_values_in_map_ents"])


if __name__ == "__main__":
    unittest.main()
