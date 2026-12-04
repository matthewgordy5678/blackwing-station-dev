r"""Merge checks for Muse's 12-01 makers (FX & Lighting, Door & Debris, Trap, Power-Up) + the tool guides.

    py -3.12 -m unittest tools/tests/test_muse_makers_1201.py -v      (from blackwing_bo7_prototype)

Registry entry + icon + guide page for each tool, game_targets rows, the three windows main PC wrote (door /
trap / power-up) open withdrawn and show real data, and nothing writes the source project. Never touches the game
or kronos\mods (the power-up window's Build is not pressed here; test_powerup_maker covers the stage).
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
import importlib.util

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKBENCH = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
IDS = ("fx_lighting_maker", "door_debris_maker", "trap_maker", "powerup_maker")


def load_pyw(name):
    loader = SourceFileLoader(name + "_pyw", os.path.join(TOOLS, name + ".pyw"))
    spec = importlib.util.spec_from_loader(name + "_pyw", loader)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class RegistryTests(unittest.TestCase):
    def test_registry_icon_guide(self):
        for tid in IDS:
            with self.subTest(tool=tid):
                with open(os.path.join(TOOLS, "registry", tid + ".json"), encoding="utf-8") as fh:
                    e = json.load(fh)
                self.assertEqual(e["id"], tid)
                for k in ("script", "icon", "guide"):
                    self.assertTrue(os.path.isfile(os.path.join(WORKBENCH, e[k])), "%s %s" % (k, e[k]))
                self.assertTrue(e["script"].endswith(".pyw"))
                with open(os.path.join(WORKBENCH, e["guide"]), encoding="utf-8") as fh:
                    self.assertNotIn("DRAFT", fh.read())

    def test_game_targets_rows(self):
        import game_targets as GT
        GT._cache.clear()
        for tid in IDS:
            with self.subTest(tool=tid):
                self.assertIn("BO7", GT.labels_for(tid))
        for tid in ("door_debris_maker", "trap_maker", "powerup_maker"):
            self.assertIn("BO3", GT.labels_for(tid))

    def test_guides_index_links_resolve(self):
        import re
        idx = os.path.join(WORKBENCH, "docs", "tool_guides", "index.md")
        with open(idx, encoding="utf-8") as fh:
            links = re.findall(r"\]\((pages/[^)]+\.md)\)", fh.read())
        self.assertGreaterEqual(len(links), 45)
        for ln in links:
            self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(idx), ln)), ln)

    def test_studio_finds_guides(self):
        import runpy
        m = runpy.run_path(os.path.join(TOOLS, "blackwing_studio.pyw"), run_name="studio_test")
        entries, _p = m["load_registry"]()
        by = {e["id"]: e for e in entries}
        for tid in IDS + ("map_maker", "perk_maker", "gum_maker"):
            with self.subTest(tool=tid):
                self.assertIsNotNone(m["guide_path"](by[tid]))

    def test_no_bw_target_vendoring(self):
        # one target list: the merged makers go through game_targets, not Muse's bw_target.py
        for fn in ("trap_maker.py", "powerup_maker.py"):
            with open(os.path.join(TOOLS, fn), encoding="utf-8") as fh:
                self.assertNotIn("import bw_target", fh.read(), fn)


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import tkinter
            tkinter.Tk().destroy()
        except Exception as e:  # noqa: BLE001
            raise unittest.SkipTest("no display: %s" % e)
        cls.tmp = tempfile.mkdtemp(prefix="muse_makers_gui_")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_door_window_lists_harvest(self):
        src = os.path.join(WORKBENCH, "data", "maps", "harvest.json")
        if not os.path.isfile(src):
            self.skipTest("no harvest.json")
        p = os.path.join(self.tmp, "harvest.json")
        shutil.copy2(src, p)
        before = open(p, "rb").read()
        m = load_pyw("door_debris_maker")
        app = m.App(p)
        try:
            app.withdraw()
            self.assertEqual(len(app.tree.get_children()), 9)
            self.assertIn("0 errors", app.status.cget("text"))
            first = app.tree.get_children()[0]
            m.DD.set_price(app.proj, first, 1250)
            out = m.DD.save_copy(app.proj, app.path)
            self.assertTrue(out.endswith("_ddm.json"))
        finally:
            app.destroy()
        self.assertEqual(open(p, "rb").read(), before)

    def test_trap_window_adds_and_saves_copy(self):
        src = os.path.join(TOOLS, "tests", "fixtures", "muse_makers", "trap_fixture_blackwing_small.json")
        p = os.path.join(self.tmp, "bw_small.json")
        shutil.copy2(src, p)
        before = open(p, "rb").read()
        m = load_pyw("trap_maker")
        app = m.App(p)
        try:
            app.withdraw()
            self.assertIn(app.target.get(), ("BO7", "BO3"))
            proj = app.proj
            room = proj["rooms"][0]["bounds"]
            app.v["x"].set(str((room["x0"] + room["x1"]) / 2))
            app.v["y"].set(str((room["y0"] + room["y1"]) / 2))
            app.v["z"].set(str(room.get("floor_z", 0)))
            app.add()
            self.assertEqual(len(app.tree.get_children()), 1)
            out = os.path.join(self.tmp, "bw_small_traps.json")
            m.TM.save_project_copy(app.proj, out, src=p)
            with open(out, encoding="utf-8") as fh:
                self.assertEqual(len(json.load(fh)["traps"]), 1)
            with self.assertRaises(ValueError):
                m.TM.save_project_copy(app.proj, p, src=p)
            app.dirty = False
        finally:
            app.destroy()
        self.assertEqual(open(p, "rb").read(), before)

    def test_powerup_window_shows_table(self):
        m = load_pyw("powerup_maker")
        app = m.App()
        try:
            app.withdraw()
            self.assertEqual(len(app.tree.get_children("#stock")), 10)
            self.assertEqual(len(app.tree.get_children("#sw")), 4)
            self.assertTrue(app.validate())
        finally:
            app.destroy()

    def test_fx_window_target_and_real_data(self):
        m = load_pyw("fx_lighting_maker")
        app = m.Maker()
        try:
            app.withdraw()
            self.assertEqual(app.target.get(), "BO7")
            self.assertIsNotNone(app.mood_mod)
        finally:
            app.destroy()


if __name__ == "__main__":
    unittest.main()
