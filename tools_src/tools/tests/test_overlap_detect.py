#!/usr/bin/env python3
"""Tests for overlap_detect.py (stdlib unittest only).

Run:  py -3.12 tools	ests	est_overlap_detect.py
All fixtures are synthetic files written to temp dirs by the tests
themselves; no repo file, zip, or game file is read here.
"""

import io
import json
import os
import sys
import tempfile
import unittest
import zipfile

_HERE = os.path.dirname(os.path.abspath(__file__))
# workbench layout: this test sits in tools/tests, overlap_detect.py in tools/
for _p in (_HERE, os.path.dirname(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import overlap_detect as od


def _write(d, name, text):
    p = os.path.join(d, name)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)
    return p


class TestCollect(unittest.TestCase):
    def test_dir_collects_py_and_pyw_top_level_only(self):
        with tempfile.TemporaryDirectory() as d:
            _write(d, "a.py", "x = 1\n")
            _write(d, "b.pyw", "y = 2\n")
            _write(d, "c.txt", "not a tool\n")
            sub = os.path.join(d, "sub")
            os.mkdir(sub)
            _write(sub, "d.py", "z = 3\n")
            deep = os.path.join(sub, "deep")
            os.mkdir(deep)
            _write(deep, "e.py", "w = 4\n")
            files = od.collect([d])
            names = sorted(f["name"] for f in files)
            # names are relative to the scanned root, one subdir deep
            self.assertEqual(names, ["a.py", "b.pyw", os.path.join("sub", "d.py")])

    def test_zip_members_read_in_memory(self):
        with tempfile.TemporaryDirectory() as d:
            zp = os.path.join(d, "t.zip")
            with zipfile.ZipFile(zp, "w") as zf:
                zf.writestr("mod_one.py", "def f():\n    return 1\n")
                zf.writestr("notes.md", "not code\n")
            files = od.collect([zp])
            self.assertEqual([f["name"] for f in files], ["mod_one.py"])
            self.assertIn("return 1", files[0]["text"])

    def test_missing_path_reported_not_fatal(self):
        files = od.collect(["/nonexistent/path/xyz"])
        self.assertEqual(len(files), 1)
        self.assertIsNone(files[0]["text"])
        self.assertIn("error", files[0])


class TestDupNames(unittest.TestCase):
    def test_same_def_name_in_two_files_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            _write(d, "one.py", "def read_obj(p):\n    return {}\n")
            _write(d, "two.py", "def read_obj(p):\n    return []\n")
            _write(d, "three.py", "def unique_here():\n    pass\n")
            f = od.analyze(od.collect([d]))
            self.assertIn("read_obj", f["dup_names"])
            self.assertEqual(f["dup_names"]["read_obj"], ["one.py", "two.py"])
            self.assertNotIn("unique_here", f["dup_names"])

    def test_identical_body_detected_and_different_body_not(self):
        with tempfile.TemporaryDirectory() as d:
            body = "def weapon_kind(n, s, t):\n    return (n, s)\n"
            _write(d, "one.py", body)
            _write(d, "two.py", body)
            _write(d, "three.py",
                   "def weapon_kind(n, s, t):\n    return (n, s, t)\n")
            f = od.analyze(od.collect([d]))
            hits = [v for v in f["identical_bodies"].values()
                    if v["name"] == "weapon_kind"]
            self.assertEqual(len(hits), 1)
            self.assertEqual(sorted(hits[0]["files"]), ["one.py", "two.py"])

    def test_syntax_error_file_reported_not_fatal(self):
        with tempfile.TemporaryDirectory() as d:
            _write(d, "bad.py", "def broken(:\n")
            _write(d, "good.py", "def ok():\n    pass\n")
            f = od.analyze(od.collect([d]))
            self.assertEqual(f["files_seen"], 2)
            self.assertEqual(len(f["parse_errors"]), 1)
            self.assertEqual(f["parse_errors"][0]["file"], "bad.py")


class TestWrappersAndGroups(unittest.TestCase):
    def test_runpy_file_is_thin_wrapper(self):
        with tempfile.TemporaryDirectory() as d:
            _write(d, "augments_maker.pyw",
                   '"""Second name for perk maker."""\n'
                   "import runpy\n"
                   "runpy.run_path('perk_maker.pyw', run_name='__main__')\n")
            _write(d, "perk_maker.pyw", "def main():\n    print('perk')\n")
            f = od.analyze(od.collect([d]))
            wraps = {w["file"]: w["why"] for w in f["thin_wrappers"]}
            self.assertIn("augments_maker.pyw", wraps)
            self.assertNotIn("perk_maker.pyw", wraps)

    def test_maker_core_grouping(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ["perk_maker.pyw", "perk_build.py", "perks_gen.py",
                      "mode_maker.pyw", "mode_build.py", "lonely.py"]:
                _write(d, n, "x = 1\n")
            f = od.analyze(od.collect([d]))
            self.assertIn("perk", f["maker_core_groups"])
            self.assertEqual(sorted(f["maker_core_groups"]["perk"]),
                             ["perk_build.py", "perk_maker.pyw", "perks_gen.py"])
            self.assertIn("mode", f["maker_core_groups"])
            self.assertNotIn("lonely", f["maker_core_groups"])

    def test_switch_family(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ["testmode_switch.py", "selftest_switch.py",
                      "map_pick.py"]:
                _write(d, n, "x = 1\n")
            f = od.analyze(od.collect([d]))
            self.assertEqual(f["switch_family"],
                             ["selftest_switch.py", "testmode_switch.py"])


class TestRegistry(unittest.TestCase):
    def test_coverage_and_strict_parse_failures(self):
        with tempfile.TemporaryDirectory() as d:
            reg = os.path.join(d, "registry")
            os.mkdir(reg)
            _write(reg, "good.json", json.dumps({
                "id": "good", "script": "tools\\good_tool.pyw",
                "helpers": ["good_core.py"]}))
            # single-backslash escape (\s is not a valid JSON escape):
            # strict json fails, exactly like the 3 repo registry JSONs
            _write(reg, "bad.json",
                   '{"id": "bad", "script": "tools\\some_tool.pyw"}')
            tools = {"good_tool.pyw", "good_core.py", "bad_tool.pyw",
                     "orphan.py"}
            rep = od.registry_coverage(reg, tools)
            self.assertEqual(rep["entries"], 1)
            self.assertEqual(len(rep["parse_fail"]), 1)
            self.assertEqual(rep["parse_fail"][0]["file"], "bad.json")
            self.assertEqual(sorted(rep["covered"]),
                             ["good_core.py", "good_tool.pyw"])
            self.assertEqual(rep["unregistered"], ["bad_tool.pyw", "orphan.py"])

    def test_no_registry_dir(self):
        rep = od.registry_coverage(None, {"a.py"})
        self.assertEqual(rep["unregistered"], ["a.py"])


class TestZipInventory(unittest.TestCase):
    def test_classifies_new_test_and_repo_members(self):
        with tempfile.TemporaryDirectory() as d:
            zp = os.path.join(d, "t.zip")
            with zipfile.ZipFile(zp, "w") as zf:
                zf.writestr("new_thing.py", "x=1\n")
                zf.writestr("test_new_thing.py", "x=1\n")
                zf.writestr("old_tool.py", "x=1\n")
                zf.writestr("README.md", "docs\n")
            inv = od.zip_inventory([zp], baseline=["old_tool.py"])
            v = inv["t.zip"]
            self.assertEqual(v["new_modules"], ["new_thing.py"])
            self.assertEqual(v["test_files"], ["test_new_thing.py"])
            self.assertEqual(v["repo_file_copies"], ["old_tool.py"])
            self.assertEqual(v["py_files"], 3)


class TestImportEdges(unittest.TestCase):
    def test_imports_recorded(self):
        with tempfile.TemporaryDirectory() as d:
            _write(d, "a.py", "import bw_paths\nfrom prop_match import read_obj\n")
            _write(d, "b.py", "x = 1\n")
            f = od.analyze(od.collect([d]))
            self.assertEqual(f["import_edges"]["a.py"],
                             ["bw_paths", "prop_match"])
            self.assertEqual(f["import_edges"]["b.py"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
