"""Offline Copy -> Paste -> Build package reliability: integrity, cache reuse, recovery.

Source-level evidence only; none of this proves BO7 loads the packages.
"""
import hashlib
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import bw_batch_convert as batch
import bw_map_copy_paste as copy_paste

MAP_SOURCE = '''iwmap 4
// entity 0
{
"classname" "worldspawn"
// brush 0
{
( 0 0 0 ) ( 0 1 0 ) ( 1 1 0 ) wall 0 0 0 1 1
( 0 0 1 ) ( 1 0 1 ) ( 1 1 1 ) wall 0 0 0 1 1
( 0 0 0 ) ( 1 0 0 ) ( 1 0 1 ) wall 0 0 0 1 1
( 0 1 0 ) ( 0 1 1 ) ( 1 1 1 ) wall 0 0 0 1 1
( 0 0 0 ) ( 0 0 1 ) ( 0 1 1 ) wall 0 0 0 1 1
( 1 0 0 ) ( 1 1 0 ) ( 1 1 1 ) wall 0 0 0 1 1
}
}
'''


def tree_hashes(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in Path(root).rglob("*") if p.is_file()}


def statuses(report):
    return {row["map"]: row["status"] for row in report["maps"]}


class PackageRecoveryTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.base = Path(self._td.name)
        self.src = self.base / "src" / "proj"
        (self.src / "texture_assets").mkdir(parents=True)
        (self.src / "texture_assets" / "wall.png").write_bytes(b"PNG")
        for name in ("a.map", "b.map"):
            (self.src / name).write_text(MAP_SOURCE, encoding="utf-8")
        self.out = self.base / "out"
        self.before = tree_hashes(self.src)

    def test_package_contains_map_data_and_dependency_report(self):
        report = batch.convert_project(self.src, self.out)
        self.assertEqual(statuses(report), {"a.map": "converted", "b.map": "converted"})
        for row in report["maps"]:
            self.assertEqual(row["package_integrity"], "verified_archive_hash_and_source_manifest")
            self.assertFalse(row["native_loading_verified"])
            self.assertFalse(row["playable"])
        with zipfile.ZipFile(self.out / "a.bwmap.zip") as z:
            self.assertIsNone(z.testzip())
            names = z.namelist()
            for expected in ("map_intermediate.json", "geometry/brush_geometry.json",
                             "source/map_source/a.map", "dependencies.json"):
                self.assertIn(expected, names)
        self.assertEqual(self.before, tree_hashes(self.src))

    def test_second_build_reuses_valid_cache_without_rebuilding(self):
        batch.convert_project(self.src, self.out)
        with patch.object(batch.intermediate, "build_package") as build:
            report = batch.convert_project(self.src, self.out)
        build.assert_not_called()
        self.assertEqual(statuses(report), {"a.map": "unchanged", "b.map": "unchanged"})

    def test_truncated_garbage_and_deleted_packages_are_rebuilt(self):
        batch.convert_project(self.src, self.out)
        pkg = self.out / "a.bwmap.zip"
        for damage in (lambda: pkg.write_bytes(pkg.read_bytes()[:50]),
                       lambda: pkg.write_bytes(b"not a zip"),
                       lambda: pkg.unlink()):
            damage()
            report = batch.convert_project(self.src, self.out)
            self.assertEqual(statuses(report)["a.map"], "converted")
            self.assertEqual(statuses(report)["b.map"], "unchanged")
            with zipfile.ZipFile(pkg) as z:
                self.assertIsNone(z.testzip())

    def test_changed_source_invalidates_cache(self):
        batch.convert_project(self.src, self.out)
        (self.src / "a.map").write_text(MAP_SOURCE + "// edit\n", encoding="utf-8")
        report = batch.convert_project(self.src, self.out)
        self.assertEqual(statuses(report), {"a.map": "converted", "b.map": "unchanged"})

    def test_malformed_manifest_shapes_do_not_crash_and_trigger_rebuild(self):
        batch.convert_project(self.src, self.out)
        manifest = self.out / "batch_manifest.json"
        for text in ("{bad", "[1,2]", '{"source_hashes": [], "maps": {}}',
                     '{"source_hashes": {}, "maps": "x"}'):
            manifest.write_text(text, encoding="utf-8")
            report = batch.convert_project(self.src, self.out)
            self.assertEqual(statuses(report), {"a.map": "converted", "b.map": "converted"}, text)

    def test_interrupted_build_leaves_no_partial_package_and_keeps_previous(self):
        batch.convert_project(self.src, self.out)
        pkg = self.out / "a.bwmap.zip"
        good = pkg.read_bytes()
        (self.src / "a.map").write_text(MAP_SOURCE + "// edit\n", encoding="utf-8")

        def interrupted(mp, staged, **kwargs):
            Path(staged).write_bytes(b"half written")
            raise KeyboardInterrupt()

        with patch.object(batch.intermediate, "build_package", side_effect=interrupted):
            with self.assertRaises(KeyboardInterrupt):
                batch.convert_project(self.src, self.out)
        self.assertEqual(list(self.out.glob("*.building.zip")), [])
        self.assertEqual(pkg.read_bytes(), good)
        report = batch.convert_project(self.src, self.out)
        self.assertEqual(statuses(report)["a.map"], "converted")

    def test_failed_build_is_reported_and_cleans_staging(self):
        def broken(mp, staged, **kwargs):
            Path(staged).write_bytes(b"half")
            raise RuntimeError("boom")

        with patch.object(batch.intermediate, "build_package", side_effect=broken):
            report = batch.convert_project(self.src, self.out)
        self.assertEqual(statuses(report), {"a.map": "failed", "b.map": "failed"})
        self.assertEqual(list(self.out.glob("*.building.zip")), [])

    def test_missing_dependency_root_names_the_path(self):
        with self.assertRaisesRegex(FileNotFoundError, "Dependency root is missing"):
            batch.convert_project(self.src, self.out, dependency_roots=[self.base / "nope"])

    def test_unresolved_reference_is_reported_not_hidden(self):
        (self.src / "c.map").write_text(MAP_SOURCE + "// ref texture_assets/absent.png\n", encoding="utf-8")
        report = batch.convert_project(self.src, self.out)
        row = next(r for r in report["maps"] if r["map"] == "c.map")
        self.assertEqual(row["status"], "converted")
        self.assertIn("unresolved", row)

    def test_copy_project_reuses_cache_and_bad_catalog_is_not_overwritten(self):
        ws = self.base / "client"
        mods = self.base / "mods"
        copy_paste.copy_project(self.src, ws, dependency_roots=[], mods_root=mods)
        again = copy_paste.copy_project(self.src, ws, dependency_roots=[], mods_root=mods)
        self.assertEqual(set(statuses(again).values()), {"unchanged"})
        state = ws / "data" / "client_state.json"
        state.write_text("{bad", encoding="utf-8")
        with self.assertRaises(copy_paste.CopyPasteError):
            copy_paste.copy_project(self.src, ws, dependency_roots=[], mods_root=mods)
        self.assertEqual(state.read_text(encoding="utf-8"), "{bad")
        self.assertEqual(self.before, tree_hashes(self.src))


if __name__ == "__main__":
    unittest.main()
