from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import bo3_map_intermediate as intermediate  # noqa: E402


class PrefabExpansionTests(unittest.TestCase):
    def test_lightweight_prefab_scan_keeps_materials_and_model_transform(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "prefab.map"
            path.write_text(
                'iwmap 4\n'
                '// entity 0\n{\n'
                '"classname" "misc_model"\n'
                '"model" "_prefabs/child.map"\n'
                '"origin" "1 2 3"\n'
                '"angles" "0 90 0"\n'
                '"modelscale_vec" "2 2 2"\n}\n'
                '// entity 1\n{\n"classname" "worldspawn"\n'
                '// brush 0\n{\n'
                '( 0 0 0 ) ( 1 0 0 ) ( 0 1 0 ) stone_wall 64 64 0 0 0 0 lightmap_gray 1 1 0 0 0 0\n'
                '}\n}\n',
                encoding="utf-8",
            )
            result = intermediate._parse_prefab_dependencies(path)
            self.assertEqual(result["materials"], ["stone_wall"])
            self.assertEqual(len(result["model_refs"]), 1)
            self.assertEqual(result["model_refs"][0]["model"], "_prefabs/child.map")
            self.assertEqual(result["model_refs"][0]["origin"], [1.0, 2.0, 3.0])
            self.assertEqual(result["model_refs"][0]["angles"], "0 90 0")
            self.assertEqual(result["model_refs"][0]["scale"], "2 2 2")

    def test_repeated_nested_instances_keep_transforms_but_parse_definitions_once(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "main.map"
            prefab_a = root / "_prefabs" / "a.map"
            prefab_b = root / "_prefabs" / "b.map"
            for path in (source, prefab_a, prefab_b):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("fixture", encoding="utf-8")
            all_files = [(root, source), (root, prefab_a), (root, prefab_b)]
            by_stem = {path.stem.casefold(): [(root, path)] for _base, path in all_files}
            root_doc = {"materials": [], "model_refs": [
                {"model": "_prefabs/a.map", "entity": "root-a0", "origin": "10 20 30",
                 "angles": "0 90 0", "scale": "1"},
                {"model": "_prefabs/a.map", "entity": "root-a1", "origin": "40 50 60",
                 "angles": "0 180 0", "scale": "2"},
            ]}
            a_doc = {"materials": ["wall_mat"], "model_refs": [
                {"model": "_prefabs/b.map", "entity": "a-b0", "origin": "1 2 3",
                 "angles": "0 0 0", "scale": "0.5"},
                {"model": "_prefabs/b.map", "entity": "a-b1", "origin": "4 5 6",
                 "angles": "0 45 0", "scale": "1.25"},
            ]}
            b_doc = {"materials": [], "model_refs": [
                {"model": "mustafar_prop", "entity": "b-model"},
            ]}

            def parse(path):
                path = Path(path).resolve()
                if path == prefab_a.resolve():
                    return a_doc
                if path == prefab_b.resolve():
                    return b_doc
                raise AssertionError(f"unexpected prefab parse: {path}")

            with mock.patch.object(intermediate, "_parse_prefab_dependencies", side_effect=parse) as parse_map:
                resolved, missing, asset_refs = intermediate._expand_prefabs(
                    source, root_doc, by_stem, all_files
                )

            self.assertEqual(missing, [])
            self.assertEqual(parse_map.call_count, 2)
            self.assertEqual(len(resolved), 4)
            roots = [row for row in resolved if row["source_map"] == str(source.resolve())]
            nested = [row for row in resolved if row["source_map"] == str(prefab_a.resolve())]
            self.assertEqual([row["placement"] for row in roots], [
                {"origin": "10 20 30", "angles": "0 90 0", "scale": "1"},
                {"origin": "40 50 60", "angles": "0 180 0", "scale": "2"},
            ])
            self.assertEqual([row["placement"] for row in nested], [
                {"origin": "1 2 3", "angles": "0 0 0", "scale": "0.5"},
                {"origin": "4 5 6", "angles": "0 45 0", "scale": "1.25"},
            ])
            self.assertIn(("model", "mustafar_prop"), asset_refs)
            self.assertIn(("radiant_material", "wall_mat"), asset_refs)

    def test_recursive_cycle_is_recorded_and_does_not_reparse_root(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "main.map"
            prefab = root / "_prefabs" / "loop.map"
            source.write_text("fixture", encoding="utf-8")
            prefab.parent.mkdir(parents=True)
            prefab.write_text("fixture", encoding="utf-8")
            all_files = [(root, source), (root, prefab)]
            by_stem = {path.stem.casefold(): [(root, path)] for _base, path in all_files}
            root_doc = {"materials": [], "model_refs": [
                {"model": "_prefabs/loop.map", "entity": "root", "origin": "0 0 0"},
            ]}
            loop_doc = {"materials": [], "model_refs": [
                {"model": "main.map", "entity": "cycle", "origin": "1 0 0"},
            ]}
            with mock.patch.object(intermediate, "_parse_prefab_dependencies", return_value=loop_doc) as parse_map:
                resolved, missing, _asset_refs = intermediate._expand_prefabs(
                    source, root_doc, by_stem, all_files
                )
            self.assertEqual(missing, [])
            self.assertEqual(parse_map.call_count, 1)
            self.assertTrue(any(row.get("cycle") for row in resolved))


if __name__ == "__main__":
    unittest.main()
