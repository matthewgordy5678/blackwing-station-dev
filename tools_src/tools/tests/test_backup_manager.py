"""Tests for tools\\bw_backup.py + backup_manager.pyw (main pc helper BACKUP / UNDO, 11-29).

    E:\\bw_tools_build\\venv\\Scripts\\python.exe -I tools\\tests\\test_backup_manager.py

Everything writes into a NEW sandbox folder %TEMP%\\bw_backup_test_<time> (left in place: these tests never delete
anything). The real D:\\zm_bo7_backups is only READ (list, legacy guesses, one legacy file restored into the sandbox;
the clean-up check there is a dry run). Live mod files are only read and must stay byte-identical.
"""
import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import bw_backup as B  # noqa: E402

SANDBOX = os.path.join(tempfile.gettempdir(), "bw_backup_test_" + datetime.datetime.now().strftime("%m%d_%H%M%S"))
REAL_BACKUPS = B.backup_dir()


def wr(p, text):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)


def rd(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


class Sandbox(unittest.TestCase):
    n = 0

    def setUp(self):
        Sandbox.n += 1
        self.dir = os.path.join(SANDBOX, "%02d_%s" % (Sandbox.n, self._testMethodName))
        self.rm = {"mod": os.path.join(self.dir, "mod"), "workbench": os.path.join(self.dir, "workbench")}
        self.bk = os.path.join(self.dir, "backups")
        self.lua = os.path.join(self.rm["mod"], "lua", "a_post.lua")
        self.gsc = os.path.join(self.rm["mod"], "scripts", "zm_a.gsc")
        self.py = os.path.join(self.rm["workbench"], "tools", "x.py")
        wr(self.lua, "local A = {}\nA.v = 1\nreturn A\n")
        wr(self.gsc, "init()\n{\n    level.a = 1;\n}\n")
        wr(self.py, "print('v1')\n")

    def test_backup_layout_and_manifest(self):
        bid = B.backup([self.lua, self.gsc, self.py], "unit", tool="test", backup_root=self.bk, root_map=self.rm)
        folder = os.path.join(self.bk, bid)
        self.assertTrue(os.path.isfile(os.path.join(folder, "mod", "lua", "a_post.lua")))
        self.assertTrue(os.path.isfile(os.path.join(folder, "workbench", "tools", "x.py")))
        with open(os.path.join(folder, "manifest.json"), encoding="utf-8") as fh:
            m = json.load(fh)
        self.assertEqual(m["format"], B.FORMAT)
        self.assertEqual(m["label"], "unit")
        self.assertEqual(m["tool"], "test")
        f = m["files"][0]
        for k in ("original", "root", "rel", "stored", "size", "sha1", "mtime", "existed"):
            self.assertIn(k, f)
        self.assertEqual(f["sha1"], B.sha1(self.lua))
        ls = B.list(self.bk)
        self.assertEqual([e["id"] for e in ls], [bid])
        self.assertEqual(ls[0]["count"], 3)
        self.assertEqual(ls[0]["kind"], "bw")
        bid2 = B.backup([self.lua], "unit", backup_root=self.bk, root_map=self.rm)  # same minute -> unique id
        self.assertNotEqual(bid, bid2)

    def test_restore_then_undo_the_restore(self):
        bid = B.backup([self.lua, self.gsc], "before_edit", backup_root=self.bk, root_map=self.rm)
        wr(self.lua, "local A = {}\nA.v = 2\nreturn A\n")
        wr(self.gsc, "init()\n{\n    level.a = 2;\n}\n")
        c = B.compare(os.path.join(self.bk, bid, "mod", "lua", "a_post.lua"), self.lua)
        self.assertEqual(c["status"], "different")
        self.assertIn("-A.v = 1", c["diff"])
        self.assertIn("+A.v = 2", c["diff"])
        r = B.restore(bid, backup_root=self.bk, root_map=self.rm)
        self.assertEqual(len(r["restored"]), 2)
        self.assertIn("A.v = 1", rd(self.lua))
        self.assertIn("level.a = 1", rd(self.gsc))
        undo = r["undo_id"]
        self.assertTrue(undo.split("_", 2)[2].startswith("undo_"))
        r2 = B.restore(undo, backup_root=self.bk, root_map=self.rm)  # undo the restore
        self.assertIn("A.v = 2", rd(self.lua))
        self.assertIn("level.a = 2", rd(self.gsc))
        self.assertTrue(r2["undo_id"])

    def test_partial_restore(self):
        bid = B.backup([self.lua, self.py], "p", backup_root=self.bk, root_map=self.rm)
        wr(self.lua, "changed\n")
        wr(self.py, "changed\n")
        r = B.restore(bid, files=[self.py], backup_root=self.bk, root_map=self.rm)
        self.assertEqual(r["restored"], [self.py])
        self.assertEqual(rd(self.py), "print('v1')\n")
        self.assertEqual(rd(self.lua), "changed\n")

    def test_new_file_is_never_deleted(self):
        newf = os.path.join(self.rm["mod"], "lua", "new_post.lua")
        bid = B.backup([newf], "new", backup_root=self.bk, root_map=self.rm)
        wr(newf, "made later\n")
        r = B.restore(bid, backup_root=self.bk, root_map=self.rm)
        self.assertEqual(r["restored"], [])
        self.assertTrue(os.path.isfile(newf))
        self.assertIn("never deleted", r["skipped"][0][1])

    def test_damaged_copy_not_restored(self):
        bid = B.backup([self.lua], "dmg", backup_root=self.bk, root_map=self.rm)
        wr(os.path.join(self.bk, bid, "mod", "lua", "a_post.lua"), "corrupt\n")
        wr(self.lua, "now\n")
        r = B.restore(bid, backup_root=self.bk, root_map=self.rm)
        self.assertEqual(r["restored"], [])
        self.assertEqual(rd(self.lua), "now\n")

    def test_partial_root_map_never_writes_elsewhere(self):
        bid = B.backup([self.lua, self.py], "rm", backup_root=self.bk, root_map=self.rm)
        r = B.restore(bid, backup_root=self.bk, root_map={"mod": self.rm["mod"]})
        self.assertEqual(len(r["restored"]), 1)
        self.assertEqual(len(r["skipped"]), 1)

    def test_legacy_needs_picked_targets(self):
        leg = os.path.join(self.bk, "1129_0101_handmade")
        wr(os.path.join(leg, "a_post.lua"), "local A = {}\nA.v = 0\nreturn A\n")
        wr(os.path.join(leg, "README.txt"), "changed %s\n" % self.lua)
        files = B.legacy_files("1129_0101_handmade", self.bk, self.rm)
        f = next(x for x in files if x["rel"] == "a_post.lua")
        self.assertTrue(f["guess"])
        self.assertEqual(f["confidence"], "notes")
        self.assertEqual(os.path.normcase(f["target"]), os.path.normcase(self.lua))
        self.assertTrue(next(x for x in files if x["rel"] == "README.txt")["note"])
        with self.assertRaises(ValueError):
            B.restore("1129_0101_handmade", backup_root=self.bk, root_map=self.rm)
        with self.assertRaises(ValueError):
            B.restore("1129_0101_handmade", files=[{"stored": self.py, "target": self.lua}], backup_root=self.bk)
        r = B.restore("1129_0101_handmade", files=[{"stored": f["stored"], "target": self.lua}],
                      backup_root=self.bk, root_map=self.rm)
        self.assertIn("A.v = 0", rd(self.lua))
        self.assertTrue(r["undo_id"])
        self.assertEqual(B.list(self.bk)[0]["kind"], "bw")

    def test_cleanup_needs_confirm(self):
        B.backup([self.lua], "old", backup_root=self.bk, root_map=self.rm)
        before = sorted(os.listdir(self.bk))
        r = B.cleanup(0, backup_root=self.bk)
        self.assertEqual(len(r["would_delete"]), 1)
        self.assertEqual(r["deleted"], [])
        self.assertEqual(sorted(os.listdir(self.bk)), before)


class RealData(unittest.TestCase):
    """reads the real D:\\zm_bo7_backups and live mod; writes only into the sandbox"""

    def test_list_and_index_real(self):
        ls = B.list()
        self.assertGreater(len(ls), 50)
        ix = B.build_legacy_index(write=False)
        self.assertIn("1129_0839_frontend_autoopen", ix["backups"])
        f = ix["backups"]["1129_0839_frontend_autoopen"]["files"][0]
        self.assertTrue(f["guess"])
        self.assertTrue(f["target"].lower().endswith(r"mods\blackwing_menu\lua\blackwing_frontend_post.lua"))
        f = next(x for x in ix["backups"]["1129_1257_charmaker"]["files"] if not x["note"])
        self.assertEqual(f["confidence"], "manifest")
        self.assertFalse(f["guess"])

    def test_real_cleanup_is_dry_run(self):
        before = sorted(os.listdir(REAL_BACKUPS))
        r = B.cleanup(0)
        self.assertGreater(len(r["would_delete"]), 0)
        self.assertEqual(r["deleted"], [])
        self.assertEqual(sorted(os.listdir(REAL_BACKUPS)), before)

    def test_restore_real_legacy_file_into_scratch_copy(self):
        bid = "1129_0839_frontend_autoopen"
        f = next(x for x in B.legacy_files(bid) if x["rel"] == "blackwing_frontend_post.lua")
        live = f["target"]
        live_sha = B.sha1(live)
        root, rel = B.split_root(live)
        self.assertEqual(root, "mod")
        scratch = os.path.join(SANDBOX, "real_scratch")
        scratch_target = os.path.join(scratch, "mod", rel)
        os.makedirs(os.path.dirname(scratch_target), exist_ok=True)
        shutil.copy2(live, scratch_target)  # scratch copy of the live mod file
        undo_root = os.path.join(SANDBOX, "real_undo")
        r = B.restore(bid, files=[{"stored": f["stored"], "target": scratch_target}], undo_root=undo_root,
                      root_map={"mod": os.path.join(scratch, "mod")})
        self.assertEqual(B.sha1(scratch_target), B.sha1(f["stored"]))
        self.assertEqual(B.sha1(live), live_sha, "live mod file must be untouched")
        um = B.manifest(r["undo_id"], undo_root)
        self.assertEqual(um["files"][0]["sha1"], live_sha)  # the undo backup holds the pre-restore (live) copy
        r2 = B.restore(r["undo_id"], backup_root=undo_root, root_map={"mod": os.path.join(scratch, "mod")})
        self.assertEqual(B.sha1(scratch_target), live_sha)
        self.assertTrue(r2["undo_id"])
        print("\n  real legacy restore proven in %s (live file untouched)" % scratch)


class Gui(unittest.TestCase):
    def test_window_opens_on_sandbox(self):
        import importlib.util
        import tkinter as tk
        bk = os.path.join(SANDBOX, "gui_backups")
        mod = os.path.join(SANDBOX, "gui_mod")
        wr(os.path.join(mod, "lua", "g_post.lua"), "x = 1\n")
        B.backup([os.path.join(mod, "lua", "g_post.lua")], "gui", backup_root=bk, root_map={"mod": mod})
        os.environ["BW_BACKUPS"] = bk
        try:
            spec = importlib.util.spec_from_file_location("backup_manager", os.path.join(TOOLS, "backup_manager.pyw"))
            bm = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(bm)
            root = tk.Tk()
            root.withdraw()
            app = bm.App(root)
            for _ in range(60):
                root.update()
                if app.backups:
                    break
                root.after(50)
            self.assertEqual(len(app.backups), 1)
            app.btree.selection_set(app.backups[0]["id"])
            for _ in range(60):
                root.update()
                if app.files:
                    break
                root.after(50)
            self.assertEqual(len(app.files), 1)
            app.ftree.selection_set("0")
            root.update()
            app.show_diff()
            self.assertIn("backup :", app.diff.get("1.0", "end"))
            root.destroy()
        finally:
            os.environ.pop("BW_BACKUPS", None)


if __name__ == "__main__":
    os.makedirs(SANDBOX, exist_ok=True)
    print("sandbox: %s (kept, nothing deleted)" % SANDBOX)
    unittest.main(verbosity=2)
