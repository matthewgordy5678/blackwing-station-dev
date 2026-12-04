import os
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import bo3_map_intermediate as intermediate  # noqa: E402


def map_text(entities):
    return "iwmap 4\n" + "\n".join("// entity %d\n{\n" % index + "\n".join(f'\"{k}\" \"{v}\"' for k, v in e.items()) + "\n}" for index, e in enumerate(entities)) + "\n"


class PrefabDependencyTests(unittest.TestCase):
    def test_nested_prefabs_and_model_placement_are_preserved(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            prefab_dir = root / "map_source" / "_prefabs"
            prefab_dir.mkdir(parents=True)
            model_dir = root / "model_export"
            model_dir.mkdir()
            main = root / "main.map"
            main.write_text(map_text([
                {"classname": "worldspawn"},
                {"classname": "misc_prefab", "model": "_prefabs/outer.map",
                 "origin": "100 200 300", "angles": "0 90 0", "modelscale": "2"},
            ]), encoding="utf-8")
            outer = prefab_dir / "outer.map"
            outer.write_text(map_text([
                {"classname": "worldspawn"},
                {"classname": "misc_prefab", "model": "_prefabs/inner.map",
                 "origin": "1 2 3", "angles": "0 0 45", "modelscale_vec": "1 2 1"},
            ]), encoding="utf-8")
            inner = prefab_dir / "inner.map"
            inner.write_text(map_text([
                {"classname": "worldspawn"},
                {"classname": "misc_model", "model": "models/custom/foo.xmodel_export",
                 "origin": "4 5 6", "angles": "5 6 7", "modelscale": "0.5"},
            ]), encoding="utf-8")
            custom_model = model_dir / "foo.xmodel_export"
            custom_model.write_text("original model source", encoding="utf-8")

            scan = intermediate.dependency_scan(main, root)
            prefabs = scan["prefab_expansion"]["resolved"]
            self.assertEqual([Path(row["resolved_path"]).name for row in prefabs], ["outer.map", "inner.map"])
            self.assertEqual(prefabs[0]["placement"], {"origin": [100.0, 200.0, 300.0], "angles": "0 90 0", "scale": "2"})
            self.assertEqual(prefabs[1]["placement"], {"origin": [1.0, 2.0, 3.0], "angles": "0 0 45", "scale": "1 2 1"})
            pref_refs = [r for r in scan["resolved_references"] if r["kind"] == "prefab_map"]
            self.assertEqual(len(pref_refs), 2)
            self.assertTrue(all("placement" in row and "source_map" in row for row in pref_refs))
            self.assertTrue(any(Path(p).name == "foo.xmodel_export" for row in scan["resolved_references"] for p in row["files"]))
            self.assertFalse([row for row in scan["unresolved_references"] if row["kind"] == "prefab_map"])
            self.assertFalse(scan["prefab_expansion"]["flattened_geometry"])

    def test_missing_nested_prefab_is_explicit(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "source.map"
            source.write_text(map_text([{"classname": "worldspawn"},
                                        {"classname": "misc_prefab", "model": "_prefabs/missing.map"}]), encoding="utf-8")
            scan = intermediate.dependency_scan(source, root)
            missing = [r for r in scan["unresolved_references"] if r["kind"] == "prefab_map"]
            self.assertEqual(len(missing), 1)
            self.assertEqual(missing[0]["reason"], "not found")


if __name__ == "__main__":
    unittest.main()
