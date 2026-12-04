import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import bo3_map_intermediate as intermediate


def map_source():
    entities = [
        {"classname": "worldspawn", "skyboxmodel": "skybox_default_sunset",
         "lutmaterial": "luts_t7_default", "ssi": "default_night", "wsi": "default_day",
         "fsi": "default", "numOmniShadowSlices": "24"},
        {"classname": "volume_sun", "shadowBiasScale": "1", "shadowSplitDistance": "2000", "ssi1": "default_night"},
        {"classname": "volume_worldfog", "fsi": "zm_outbreak_red_fog", "DISABLE_FOG": "0"},
        {"classname": "reflection_probe", "origin": "10 20 30", "radius": "1024", "grid_density": "16"},
        {"classname": "light", "origin": "1 2 3", "_color": "1 0.42 0.12", "radius": "520",
         "PRIMARY_NOSHADOWMAP": "0", "shadowUpdate": "Never"},
    ]
    return "iwmap 4\n" + "\n".join(
        f"// entity {i}\n{{\n" + "\n".join(f'"{k}" "{v}"' for k, v in entity.items()) + "\n}"
        for i, entity in enumerate(entities)) + "\n"


class LightingEnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "mustafar.map"
        self.source.write_text(map_source(), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_environment_records_preserve_source_keys_without_synthesis(self):
        parsed = intermediate.parse_map(self.source)
        lighting = intermediate.lighting_environment(parsed)
        self.assertEqual(lighting["counts"], {"point_lights": 1, "worldspawn": 1,
            "sun_volumes": 1, "fog_volumes": 1, "reflection_probes": 1, "ambient_entities": 0})
        self.assertEqual(lighting["point_lights"][0]["keys"]["_color"], "1 0.42 0.12")
        self.assertEqual(lighting["worldspawn"][0]["keys"]["skyboxmodel"], "skybox_default_sunset")
        self.assertEqual(lighting["fog_entities"][0]["keys"]["fsi"], "zm_outbreak_red_fog")
        self.assertNotIn("intensity", lighting["point_lights"][0]["keys"])
        self.assertNotIn("intensity", lighting["source_field_inventory"]["point_lights"])
        self.assertIn("Sun direction/intensity", " ".join(lighting["limitations"]))
        self.assertIn({"entity": "e1", "key": "ssi1", "value": "default_night"},
                      lighting["environment_asset_references"])

    def test_lightmap_face_token_is_not_reported_as_a_bake_asset(self):
        parsed = intermediate.parse_map(self.source)
        parsed["brushes"] = [{"faces_iwmap": ["face material wall_a lightmap_gray 16384 16384"]}]
        lighting = intermediate.lighting_environment(parsed)
        self.assertEqual(lighting["radiant_lightmap_material_references"], ["lightmap_gray"])
        self.assertEqual(lighting["baked_lightmap_asset_status"], "not_assessed_by_radiant_parser")

    def test_package_includes_lighting_index_and_full_sidecar(self):
        output = self.root / "mustafar.bwmap.zip"
        intermediate.build_package(self.source, output, source_root=self.root, display_name="Mustafar")
        with zipfile.ZipFile(output) as archive:
            manifest = json.loads(archive.read("map_intermediate.json"))
            lighting = json.loads(archive.read("lighting_environment.json"))
        self.assertEqual(manifest["lighting_environment"]["counts"]["point_lights"], 1)
        self.assertEqual(lighting["point_lights"][0]["origin"], [1.0, 2.0, 3.0])
        self.assertFalse(lighting["compiled_for_bo7"])
        self.assertEqual(self.source.read_text(encoding="utf-8"), map_source())


if __name__ == "__main__":
    unittest.main()
