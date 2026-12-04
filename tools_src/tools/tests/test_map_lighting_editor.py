import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import map_lighting_editor as editor


class LightingEditorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.package = self.root / "map.bwmap.zip"
        self.manifest = {"schema": "blackwing.map_intermediate", "map": {"name": "Mustafar"},
                         "lights": [{"entity": "e2", "origin": [1, 2, 3], "color": "0.8 0.3 0.1",
                                     "intensity": "450", "radius": "128", "keys": {"_color": "0.8 0.3 0.1",
                                     "intensity": "450", "radius": "128", "_light": "450"}}]}
        with zipfile.ZipFile(self.package, "w") as zf:
            zf.writestr("map_intermediate.json", json.dumps(self.manifest))
            zf.writestr("geometry/brush_geometry.json", json.dumps({"brushes": []}))
            zf.writestr("entities_lighting_collision.json", json.dumps({"entities": [
                {"id": "e0", "keys": {"classname": "worldspawn", "_color": "0.1 0.2 0.3", "sun_intensity": "1.5"}},
                {"id": "e2", "keys": {"classname": "light", "_color": "0.8 0.3 0.1", "intensity": "450", "radius": "128"}}]}))

    def tearDown(self):
        self.tmp.cleanup()

    def test_source_lights_and_atmosphere_are_preserved(self):
        result = editor.load_lighting_package(self.package)
        self.assertEqual(result["lights"][0], self.manifest["lights"][0])
        self.assertEqual(result["atmosphere_entities"][0]["keys"]["sun_intensity"], "1.5")
        self.assertEqual(result["map"]["name"], "Mustafar")

    def test_preview_override_does_not_mutate_source(self):
        result = editor.load_lighting_package(self.package)
        before = json.dumps(result["lights"], sort_keys=True)
        preview = editor.preview_light(result["lights"][0], {"intensity": 700, "radius": 256})
        self.assertEqual(preview["intensity"], 700)
        self.assertEqual(preview["origin"], [1, 2, 3])
        self.assertEqual(json.dumps(result["lights"], sort_keys=True), before)

    def test_sidecar_is_preview_only_and_hash_bound(self):
        result = editor.load_lighting_package(self.package)
        output = editor.save_sidecar(result, {"e2": {"intensity": 700}}, self.root / "lighting.json")
        doc = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(doc["schema"], editor.SCHEMA)
        self.assertEqual(doc["package_sha256"], result["package_sha256"])
        self.assertTrue(doc["source_read_only"])
        self.assertFalse(doc["bo7_native_lighting_compiled"])

    def test_sidecar_cannot_overwrite_source_package(self):
        result = editor.load_lighting_package(self.package)
        original = self.package.read_bytes()
        with self.assertRaises(ValueError):
            editor.save_sidecar(result, {}, self.package)
        self.assertEqual(self.package.read_bytes(), original)

    def test_missing_native_light_features_are_reported(self):
        result = editor.load_lighting_package(self.package)
        self.assertIn("baked lightmaps", result["limits"]["preserved_but_not_compiled"])
        self.assertIn("BO7 lighting registration", result["limits"]["preserved_but_not_compiled"])


if __name__ == "__main__":
    unittest.main()
