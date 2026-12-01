"""Auto Tester checks that never touch the game (no clicks, no keys): py -3 -m unittest tests.test_auto_tester"""
import os
import sys
import tempfile
import threading
import unittest
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import auto_tester_core as C  # noqa: E402


class AutoTesterTests(unittest.TestCase):
    def test_builtin_scripts_valid(self):
        names = C.list_scripts()
        for want in ("menu_tour", "solo_match", "hero_pick_match", "switch_test"):
            self.assertIn(want, names)
        for n in names:
            self.assertEqual(C.validate_script(C.load_script(n)), [], n)

    def test_vars_and_switch_table(self):
        r = C.Runner(C.load_script("switch_test"), {"switch": "perktest"}, dry=True)
        wl = [s for s in r.steps if s["type"] == "wait_log" and s["regex"] == "perktest: DONE pass="]
        self.assertTrue(wl and wl[0]["timeout"] == 1500)
        self.assertEqual(r.final[0]["name"], "perktest")
        self.assertEqual([s for s in r.steps if s["type"] == "switch"][0]["args"], ["--quick"])

    def test_dry_run_marks_guesses(self):
        rows = C.Runner(C.load_script("hero_pick_match"), dry=True).dry_run()
        guesses = [r for r in rows if r[4]]
        self.assertTrue(any(r[3] and r[3][2] == "hero_tile" for r in guesses))

    def test_finally_may_not_click(self):
        sc = {"name": "x", "steps": [], "finally": [{"type": "click", "at": "play_tab"}]}
        self.assertTrue(C.validate_script(sc))

    def test_uncalibrated_point_refused(self):
        r = C.Runner({"name": "x", "steps": []}, dry=True)
        with self.assertRaises(C.StepFail):
            r.st_click({"type": "click", "at": "hero_tile"})  # refused before any input

    def test_merged_scripts(self):
        names = C.list_scripts()
        for want in ("pack_match", "map_pack_test"):
            self.assertIn(want, names)
        self.assertNotIn("safety", names)
        self.assertIn("pack_test", C.INPUT_STEPS)
        self.assertTrue(C.SECURITY_RUNNING and C.SECURITY_TITLE_RE.search("Windows Security Alert"))

    def test_pack_match_row_vars(self):
        import bo7_test_runner as TR
        v = TR.click_vars({"mode": "solo", "row": 5})
        self.assertEqual((v["row_y"], v["list_y"]), (377, 165))
        r = C.Runner(C.load_script("pack_match"), v, dry=True)
        rows = [s for s in r.steps if s["type"] == "click" and s.get("clicks") == 2]
        self.assertEqual(rows[0]["at"], [219, 377])
        self.assertEqual(TR.plan_args({"project": "", "bundle": "b", "key": "k", "row": 0}),
                         {"bundle": "b", "key": "k"})

    def test_shared_safety_stop(self):
        s = C.Safety([])
        a = C.Runner({"name": "a", "steps": []}, dry=True, safety=s)
        b = C.Runner({"name": "b", "steps": []}, dry=True, safety=s)
        a.stop("x")
        self.assertTrue(b.stop_event.is_set())
        self.assertEqual(b.stop_reason, "x")
        with self.assertRaises(C.StopRun):
            s.sleep(0.2)

    def test_png_writer(self):
        png = C._png_bytes(2, 1, bytearray(b"\xff\x00\x00\x00\xff\x00"))
        self.assertTrue(png.startswith(b"\x89PNG"))
        idat = png[png.index(b"IDAT") + 4:png.index(b"IEND") - 8]
        self.assertEqual(zlib.decompress(idat), b"\x00\xff\x00\x00\x00\xff\x00")

    def test_stop_runs_finally(self):
        old = C.RESULTS_ROOT
        C.RESULTS_ROOT = tempfile.mkdtemp()
        try:
            sc = {"name": "stop", "steps": [{"type": "wait", "s": 10}],
                  "finally": [{"type": "wait", "s": 0.1}]}
            r = C.Runner(sc)
            threading.Timer(0.5, lambda: r.stop("test")).start()
            self.assertEqual(r.run(), "STOPPED")
            self.assertEqual(r.records[-1]["status"], "ok")
        finally:
            C.RESULTS_ROOT = old


if __name__ == "__main__":
    unittest.main()
