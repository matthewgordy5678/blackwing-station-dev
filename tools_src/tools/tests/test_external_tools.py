import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import external_tools as X  # noqa: E402


def _fake_status(gh_found=True, gh_ver=False, ap_found=False, ap_ver=False, radiant="r.exe"):
    return {"greyhound": {"found": gh_found, "verified": gh_ver, "export_root": "x", "note": ""},
            "aperion": {"found": ap_found, "verified": ap_ver, "note": "aperion note"},
            "bo3_modtools": {"radiant": radiant, "note": "bo3"}}


class ExternalToolsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_exports_listing(self):
        g = os.path.join(self.tmp, "exported_files", "black_ops_3", "xmodels", "p7_crate")
        os.makedirs(g)
        for n in ("p7_crate_LOD0.cast", "p7_crate_LOD1.cast"):
            open(os.path.join(g, n), "wb").close()
        os.makedirs(os.path.join(self.tmp, "exported_files", "black_ops_3", "xImages"))
        open(os.path.join(self.tmp, "exported_files", "black_ops_3", "xImages", "a.png"), "wb").close()
        ex = X.greyhound_exports(os.path.join(self.tmp, "exported_files"))
        self.assertEqual(len(ex), 1)
        self.assertEqual((ex[0]["models"], ex[0]["images"]), (1, 1))  # LOD1 not counted

    def test_settings_export_dir(self):
        exe = os.path.join(self.tmp, "Greyhound.exe")
        open(exe, "wb").close()
        target = os.path.join(self.tmp, "my_exports")
        os.makedirs(target)
        with open(os.path.join(self.tmp, "settings.cfg"), "w") as fh:
            fh.write("ExportDirectory=%s\n" % target)
        self.assertEqual(X.greyhound_export_root(exe), target)
        os.remove(os.path.join(self.tmp, "settings.cfg"))
        self.assertEqual(X.greyhound_export_root(exe), os.path.join(self.tmp, "exported_files"))

    def test_import_without_describe(self):
        g = os.path.join(self.tmp, "bo3_exp", "xmodels", "p7_crate_wood_01")
        os.makedirs(g)
        open(os.path.join(g, "p7_crate_wood_01_LOD0.cast"), "wb").close()
        old = X.CATALOG_DIR, X.STATE_DIR, X.MV_FOLDERS
        X.CATALOG_DIR = os.path.join(self.tmp, "pm")
        X.STATE_DIR = os.path.join(self.tmp, "st")
        X.MV_FOLDERS = os.path.join(X.STATE_DIR, "mv.json")
        try:
            r = X.import_greyhound_export(os.path.join(self.tmp, "bo3_exp"), "test_key", describe=False)
            X.import_greyhound_export(os.path.join(self.tmp, "bo3_exp"), "test_key", describe=False)
            cat = json.load(open(r["catalog"]))
            self.assertTrue(cat["private_use_only"])
            self.assertEqual(cat["props"][0]["name"], "p7_crate_wood_01")
            self.assertEqual(len(json.load(open(X.MV_FOLDERS))["folders"]), 1)  # no duplicate
        finally:
            X.CATALOG_DIR, X.STATE_DIR, X.MV_FOLDERS = old
        with self.assertRaises(ValueError):
            X.import_greyhound_export(self.tmp, "bad key!", describe=False)

    def test_plan_ready_flags(self):
        p = os.path.join(self.tmp, "proj_x.json")
        json.dump({"rooms": [1], "props": [{"bo3_model": "a"}, {"bo3_model": "a"}]}, open(p, "w"))
        plan = X.bo3_port_plan(p, st=_fake_status())
        ready = [s["ready"] for s in plan["steps"]]
        self.assertEqual(ready, [True, True, False, False, True])  # unverified Greyhound / Aperion not ready
        plan = X.bo3_port_plan(p, st=_fake_status(gh_ver=True, ap_found=True, ap_ver=True, radiant=""))
        self.assertEqual([s["ready"] for s in plan["steps"]], [True, True, True, True, False])

    def test_unverified_never_started(self):
        old_find, old_cfg = X.find_greyhound, X.CONFIG_FILE
        X.find_greyhound = lambda: (os.path.join(self.tmp, "Greyhound.exe"), "test")
        X.CONFIG_FILE = os.path.join(self.tmp, "none.json")
        try:
            ok, msg = X.open_greyhound()
            self.assertFalse(ok)
            self.assertIn("not verified", msg)
        finally:
            X.find_greyhound, X.CONFIG_FILE = old_find, old_cfg

    def test_lnk_garbage(self):
        f = os.path.join(self.tmp, "x.lnk")
        open(f, "wb").write(b"nope")
        self.assertEqual(X.lnk_target(f), "")


if __name__ == "__main__":
    unittest.main()
