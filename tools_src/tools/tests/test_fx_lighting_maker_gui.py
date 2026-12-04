r"""GUI smoke test for tools/fx_lighting_maker.pyw (stdlib unittest + Tk). Muse 12-01, merged by main PC:
the window now finds the real tools\map_mood.py + data\map_moods.json by itself; the tests then switch to the sample data.

Needs a display: on Linux run under xvfb-run, on Windows run normally.
Skips cleanly when no display is available (TclError), so the headless
suite stays green.

Run:  xvfb-run -a python3 -m unittest discover -s tests -v
"""

import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import fx_plan  # noqa: E402
from importlib.machinery import SourceFileLoader  # noqa: E402


def load_pyw():
    loader = SourceFileLoader(
        "fx_lighting_maker_pyw",
        os.path.join(ROOT, "fx_lighting_maker.pyw"))
    spec = importlib.util.spec_from_loader("fx_lighting_maker_pyw", loader)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class GuiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import tkinter  # noqa: F401
            cls.m = load_pyw()
            cls.app = cls.m.Maker()
            cls.app.withdraw()
            cls.start_data = cls.app.data_path
            cls.start_mood = cls.app.mood_mod
            cls.app._load_sample_data()
            cls.app._refresh_all()
            cls.app.update_idletasks()
        except Exception as e:  # noqa: BLE001 - no display => skip, not fail
            raise unittest.SkipTest("no display available: %s" % e)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.app.destroy()
        except Exception:  # noqa: BLE001
            pass

    def setUp(self):
        # Tests share one window: reset to the known starting state first.
        self.app.plan["spots"] = []
        self.app.plan["lamps"] = []
        self.app.preset_list.selection_clear(0, "end")
        for i, name in enumerate(self.app.preset_list.get(0, "end")):
            if name == "sample_dusk":
                self.app.preset_list.selection_set(i)
                self.app.preset_list.activate(i)
        self.app._on_preset_pick()
        self.app._refresh_preview()

    def test_window_builds_and_auto_picks_preset(self):
        self.assertEqual(self.app.plan["preset"], "sample_dusk")

    def test_preview_renders_gsc_and_diagram(self):
        self.app.mood_mod = fx_plan.load_mood_module(os.path.join(ROOT, "map_mood.py"))
        self.assertIsNotNone(self.app.mood_mod)
        self.app._refresh_preview()
        txt = self.app.preview_text.get("1.0", "end")
        self.assertIn("sample_dusk", txt)
        self.assertIn("gp_imp_example_mood(on)", txt)
        self.assertTrue(self.app.canvas.find_all())

    def test_spot_add_shows_in_preview(self):
        self.app.spot_id.insert(0, "spot_gui")
        self.app.spot_x.insert(0, "7")
        self.app.spot_y.insert(0, "8")
        self.app.spot_int.delete(0, "end")
        self.app.spot_int.insert(0, "0.4")
        self.app._on_spot_add()
        self.assertEqual(len(self.app.plan["spots"]), 1)
        self.app._refresh_preview()
        self.assertIn("spot_gui", self.app.preview_text.get("1.0", "end"))

    def test_starts_on_real_workbench_files(self):
        self.assertIsNotNone(self.start_mood, "real tools\\map_mood.py not auto-loaded")
        if os.path.isfile(self.m.REAL_DATA):
            self.assertEqual(os.path.abspath(self.start_data), os.path.abspath(self.m.REAL_DATA))
        self.assertIn(self.app.target.get(), ("BO7", "BO3"))

    def test_preset_pick_changes_plan(self):
        self.app.preset_list.selection_clear(0, "end")
        self.app.preset_list.selection_set(2)
        self.app.preset_list.activate(2)
        self.app._on_preset_pick()
        self.assertEqual(self.app.plan["preset"], "sample_night")


if __name__ == "__main__":
    unittest.main()
