"""Unresolved-dependency classification and the Copy & Paste quick path's staged registration.

Offline source-level evidence; says nothing about BO7 loading.
"""
import json
import sys
import tempfile
import unittest
import importlib.machinery
import importlib.util
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import bo3_map_intermediate as inter
import bw_batch_convert as batch
import bw_compat
import cod_clipboard as CC

BRUSH = '''iwmap 4
// entity 0
{
"classname" "worldspawn"
// brush 0
{
( 0 0 0 ) ( 0 1 0 ) ( 1 1 0 ) %s 0 0 0 1 1
( 0 0 1 ) ( 1 0 1 ) ( 1 1 1 ) %s 0 0 0 1 1
( 0 0 0 ) ( 1 0 0 ) ( 1 0 1 ) %s 0 0 0 1 1
( 0 1 0 ) ( 0 1 1 ) ( 1 1 1 ) %s 0 0 0 1 1
( 0 0 0 ) ( 0 0 1 ) ( 0 1 1 ) %s 0 0 0 1 1
( 1 0 0 ) ( 1 1 0 ) ( 1 1 1 ) %s 0 0 0 1 1
}
}
'''


class ClassificationTests(unittest.TestCase):
    def test_tool_stock_and_real_missing_are_separated(self):
        rows = [{"kind": "radiant_material", "reference": n}
                for n in ("clip", "Trigger", "t7_metal_floor", "my_wall_tex", "umbra_volume")]
        really, tools, stock = inter.classify_unresolved(rows)
        self.assertEqual([r["reference"] for r in really], ["my_wall_tex"])
        self.assertEqual(sorted(r["reference"] for r in tools), ["Trigger", "clip", "umbra_volume"])
        self.assertEqual([r["reference"] for r in stock], ["t7_metal_floor"])
        self.assertTrue(all(r["classification"] for r in tools + stock))

    def test_only_radiant_materials_are_reclassified(self):
        rows = [{"kind": "model", "reference": "clip"}, {"kind": "model", "reference": "t7_prop"}]
        really, tools, stock = inter.classify_unresolved(rows)
        self.assertEqual(len(really), 2)
        self.assertEqual((tools, stock), ([], []))

    def test_scan_reports_three_lists_without_hiding_real_gaps(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "proj"
            root.mkdir()
            (root / "a.map").write_text(BRUSH % (("clip", "volume", "t7_floor_01", "real_missing", "clip", "trigger")),
                                        encoding="utf-8")
            scan = inter.dependency_scan(root / "a.map", root)
            self.assertEqual([r["reference"] for r in scan["unresolved_references"]], ["real_missing"])
            self.assertEqual(sorted(r["reference"] for r in scan["tool_material_references"]),
                             ["clip", "trigger", "volume"])
            self.assertEqual([r["reference"] for r in scan["stock_game_references"]], ["t7_floor_01"])


class GdtDefinitionTests(unittest.TestCase):
    def test_material_defined_in_a_gdt_is_not_also_reported_unresolved(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "proj"
            lib = Path(td) / "library"
            root.mkdir()
            lib.mkdir()
            (root / "a.map").write_text(BRUSH % (("lib_metal",) * 5 + ("truly_absent",)), encoding="utf-8")
            (lib / "core.gdt").write_text('{\n\t"lib_metal" ( "material.gdf" )\n\t{\n\t\t"colorMap" "lib_metal_c.tif"\n\t}\n}\n',
                                          encoding="utf-8")
            index = inter.build_dependency_index([root / "a.map"], [root, lib])
            scan = inter.dependency_scan(root / "a.map", [root, lib], asset_index=index)
            resolved = {r["reference"]: r for r in scan["resolved_references"]}
            self.assertIn("lib_metal", resolved)
            self.assertTrue(resolved["lib_metal"]["definition_sources"])
            self.assertEqual([r["reference"] for r in scan["unresolved_references"]], ["truly_absent"])


class IndexFastPathTests(unittest.TestCase):
    """The index skips regex work that cannot match; results must equal a full scan."""

    def test_gdt_headers_and_script_refs_survive_the_fast_path(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "proj"
            lib = Path(td) / "lib"
            root.mkdir()
            lib.mkdir()
            (root / "a.map").write_text(BRUSH % (("mat_one",) * 6), encoding="utf-8")
            # a huge-ish GDT: many property lines with no ".gdf", plus two real headers
            body = "".join('\t\t"prop%d" "value"\n' % i for i in range(5000))
            (lib / "big.gdt").write_text('{\n\t"mat_one" ( "material.gdf" )\n\t{\n' + body + '\t}\n\t"img_two" ( "image.gdf" )\n\t{\n\t}\n}\n',
                                         encoding="utf-8")
            (lib / "a.gsc").write_text('xmodel "script_prop_model"\nmaterial "script_mat"\n', encoding="utf-8")
            idx = inter.build_dependency_index([root / "a.map"], [root, lib])
            defs = idx["gdt_definitions"]
            self.assertEqual(sorted(defs), ["img_two", "mat_one"])
            refs = {Path(k).name: v for k, v in idx["text_refs"].items()}
            self.assertEqual(refs["a.gsc"], (("script_prop_model",), ("script_mat",)))
            self.assertEqual(refs["big.gdt"], ((), ()))


class PersistentScanCacheTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.base = Path(self._td.name)
        self.cache_dir = self.base / "cache"
        patcher = mock.patch.dict("os.environ", {"BW_DEP_INDEX_CACHE_DIR": str(self.cache_dir)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = self.base / "proj"
        self.lib = self.base / "lib"
        self.root.mkdir()
        self.lib.mkdir()
        (self.root / "a.map").write_text(BRUSH % (("mat_one",) * 6), encoding="utf-8")
        self.gdt = self.lib / "core.gdt"
        self.gdt.write_text('{\n\t"mat_one" ( "material.gdf" )\n\t{\n\t}\n}\n', encoding="utf-8")

    def index(self):
        inter._DEPENDENCY_INDEX_CACHE.clear()
        return inter.build_dependency_index([self.root / "a.map"], [self.root, self.lib])

    def test_second_run_is_served_from_disk_and_equal(self):
        first = self.index()
        self.assertTrue((self.cache_dir / "dependency_text_scan.json").is_file())
        with mock.patch.object(inter, "_scan_text_file", side_effect=AssertionError("re-read a cached file")):
            second = self.index()
        self.assertEqual(first["text_refs"], second["text_refs"])
        self.assertEqual({k: [(str(p), t) for p, t in v] for k, v in first["gdt_definitions"].items()},
                         {k: [(str(p), t) for p, t in v] for k, v in second["gdt_definitions"].items()})

    def test_changed_file_is_rescanned_not_served_stale(self):
        self.assertEqual(sorted(self.index()["gdt_definitions"]), ["mat_one"])
        self.gdt.write_text('{\n\t"mat_two" ( "material.gdf" )\n\t{\n\t}\n\t"mat_three" ( "image.gdf" )\n\t{\n\t}\n}\n', encoding="utf-8")
        self.assertEqual(sorted(self.index()["gdt_definitions"]), ["mat_three", "mat_two"])

    def test_corrupt_or_foreign_cache_is_ignored(self):
        self.index()
        cache = self.cache_dir / "dependency_text_scan.json"
        for text in ("{not json", "[]", '{"schema": "other", "files": {}}', '{"schema": "blackwing.dependency_text_scan/1", "files": []}'):
            cache.write_text(text, encoding="utf-8")
            self.assertEqual(sorted(self.index()["gdt_definitions"]), ["mat_one"], text)

    def test_unwritable_cache_location_does_not_break_the_scan(self):
        blocker = self.base / "blocker"
        blocker.write_text("a file, so a directory cannot be created below it", encoding="utf-8")
        with mock.patch.dict("os.environ", {"BW_DEP_INDEX_CACHE_DIR": str(blocker / "sub")}):
            self.assertEqual(sorted(self.index()["gdt_definitions"]), ["mat_one"])

    def test_deleted_files_are_pruned_from_the_cache(self):
        self.index()
        self.gdt.unlink()
        self.gdt.write_text('{\n\t"other" ( "material.gdf" )\n\t{\n\t}\n}\n', encoding="utf-8")
        self.index()
        (self.lib / "extra.gdt").write_text('{\n\t"x" ( "image.gdf" )\n\t{\n\t}\n}\n', encoding="utf-8")
        self.index()
        (self.lib / "extra.gdt").unlink()
        self.index()
        files = json.loads((self.cache_dir / "dependency_text_scan.json").read_text(encoding="utf-8"))["files"]
        self.assertFalse(any(k.endswith("extra.gdt") for k in files))


class QuickPathRegistrationTests(unittest.TestCase):
    def test_quick_map_transfer_stages_catalog_beside_output_and_not_in_game(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            src = base / "src" / "station"
            src.mkdir(parents=True)
            (src / "r1.map").write_text(BRUSH % (("clip",) * 6), encoding="utf-8")
            (src / "r2.map").write_text(BRUSH % (("volume",) * 6), encoding="utf-8")
            before = {p.name: p.read_bytes() for p in src.iterdir()}
            # Do not index the owner's configured BO3 asset roots in a unit test.
            patcher = mock.patch.object(bw_compat, "auto_asset_roots", return_value=[])
            patcher.start()
            self.addCleanup(patcher.stop)
            CC.CLIPBOARD_PATH = base / "clip" / "clipboard.json"
            out = base / "out"
            result = CC.copy_and_paste_asset("map", "bo3", "bo7", "Station", path=str(src), out_dir=str(out),
                                             log=lambda *_: None)
            self.assertTrue(result["ok"], result.get("error"))
            transfer = json.loads((out / "cross_game_map_transfer.json").read_text(encoding="utf-8"))
            staged = transfer["staged_registration"]
            self.assertIsNone(staged["error"])
            self.assertEqual(staged["map_id"], "station")
            self.assertFalse(staged["in_game_menu_visible"])
            self.assertFalse(staged["installed_to_game"])
            catalog = Path(staged["catalog"])
            self.assertTrue(catalog.is_file())
            self.assertTrue(str(catalog).startswith(str(out)))
            entry = json.loads(catalog.read_text(encoding="utf-8"))["maps"]
            self.assertEqual(len(entry), 1)
            self.assertFalse(entry[0]["playable"])
            self.assertFalse(entry[0]["native_loading_verified"])
            self.assertEqual(entry[0]["package_count"], 2)
            self.assertEqual(before, {p.name: p.read_bytes() for p in src.iterdir()})

    def test_selecting_one_map_file_converts_and_registers_only_that_map(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            src = base / "src" / "untouched_project"
            src.mkdir(parents=True)
            (src / "first_room.map").write_text(BRUSH % (("clip",) * 6), encoding="utf-8")
            (src / "neighbor.map").write_text(BRUSH % (("volume",) * 6), encoding="utf-8")
            before = {p.name: p.read_bytes() for p in src.iterdir()}
            with mock.patch.object(bw_compat, "auto_asset_roots", return_value=[]):
                CC.CLIPBOARD_PATH = base / "clip" / "clipboard.json"
                out = base / "out"
                result = CC.copy_and_paste_asset(
                    "map", "bo3", "bo7", "first_room", path=str(src / "first_room.map"),
                    out_dir=str(out), log=lambda *_: None,
                )
            self.assertTrue(result["ok"], result.get("error"))
            transfer = json.loads((out / "cross_game_map_transfer.json").read_text(encoding="utf-8"))
            self.assertEqual(transfer["converted_map_count"], 1)
            self.assertEqual(transfer["staged_registration"]["map_id"], "first_room")
            manifest = json.loads((out / "converted_maps" / "batch_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["selection_mode"], "explicit_map_selection")
            self.assertEqual([Path(p).name for p in manifest["selected_map_paths"]], ["first_room.map"])
            self.assertEqual([row["map"] for row in manifest["maps"]], ["first_room.map"])
            self.assertTrue((out / "converted_maps" / "first_room.bwmap.zip").is_file())
            self.assertFalse((out / "converted_maps" / "neighbor.bwmap.zip").exists())
            catalog = Path(transfer["staged_registration"]["catalog"])
            entry = json.loads(catalog.read_text(encoding="utf-8"))["maps"]
            self.assertEqual(len(entry), 1)
            self.assertEqual(entry[0]["package_count"], 1)
            self.assertEqual(entry[0]["id"], "first_room")
            self.assertEqual(before, {p.name: p.read_bytes() for p in src.iterdir()})

    def test_single_map_selection_rejects_paths_outside_project_root(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            src = base / "project"
            src.mkdir()
            (src / "room.map").write_text(BRUSH % (("clip",) * 6), encoding="utf-8")
            outside = base / "outside.map"
            outside.write_text(BRUSH % (("clip",) * 6), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "outside the source project"):
                batch.convert_project(src, base / "out", selected_maps=[outside])


class ClipboardGuiSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        gui_path = TOOLS / "cod_clipboard.pyw"
        loader = importlib.machinery.SourceFileLoader("blackwing_clipboard_gui_test", str(gui_path))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        cls.gui = importlib.util.module_from_spec(spec)
        loader.exec_module(cls.gui)

    def test_map_file_selection_sets_map_kind_and_map_stem(self):
        self.assertEqual(self.gui.selection_defaults(r"C:\maps\zm_example.map", "character", "blackwing_asset"),
                         ("map", "zm_example"))

    def test_map_file_selection_preserves_user_title(self):
        self.assertEqual(self.gui.selection_defaults(r"C:\maps\room.map", "weapon", "My Kino Room"),
                         ("map", "My Kino Room"))

    def test_non_map_file_selection_keeps_current_kind_and_title(self):
        self.assertEqual(self.gui.selection_defaults(r"C:\assets\texture.png", "texture", "Wall"),
                         ("texture", "Wall"))

    def test_file_picker_applies_map_defaults_to_gui_fields(self):
        class Value:
            def __init__(self, value):
                self.value = value

            def get(self):
                return self.value

            def set(self, value):
                self.value = value

        app = object.__new__(self.gui.ClipboardApp)
        app.kind_var = Value("character")
        app.name_var = Value("blackwing_asset")
        app.path_var = Value("")
        with mock.patch.object(self.gui.filedialog, "askopenfilename",
                                return_value=r"C:\maps\zm_single.map"):
            app._browse()
        self.assertEqual(app.kind_var.get(), "map")
        self.assertEqual(app.name_var.get(), "zm_single")
        self.assertEqual(app.path_var.get(), r"C:\maps\zm_single.map")


class QuickPathMapIdTests(unittest.TestCase):
    def test_catalog_id_follows_typed_name_not_copied_folder(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            src = base / "harvest_feast_copy"
            src.mkdir()
            (src / "a.map").write_text(BRUSH % (("clip",) * 6), encoding="utf-8")
            patcher = mock.patch.object(bw_compat, "auto_asset_roots", return_value=[])
            patcher.start()
            self.addCleanup(patcher.stop)
            CC.CLIPBOARD_PATH = base / "clip" / "clipboard.json"
            out = base / "out"
            result = CC.copy_and_paste_asset("map", "bo3", "bo7", "Harvest Feast", path=str(src),
                                             out_dir=str(out), log=lambda *_: None)
            self.assertTrue(result["ok"], result.get("error"))
            transfer = json.loads((out / "cross_game_map_transfer.json").read_text(encoding="utf-8"))
            self.assertEqual(transfer["staged_registration"]["map_id"], "harvest_feast")
            maps = json.loads(Path(transfer["staged_registration"]["catalog"]).read_text(encoding="utf-8"))["maps"]
            self.assertEqual((maps[0]["id"], maps[0]["name"]), ("harvest_feast", "Harvest Feast"))


if __name__ == "__main__":
    unittest.main()
