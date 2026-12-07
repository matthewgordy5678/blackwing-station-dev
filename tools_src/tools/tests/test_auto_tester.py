"""Auto Tester checks that never touch the game (no clicks, no keys): py -3 -m unittest tests.test_auto_tester"""
import os
import hashlib
import importlib.machinery
import importlib.util
import json
import sys
import tempfile
import threading
import unittest
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import auto_tester_core as C  # noqa: E402

_GUI_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "auto_tester.pyw")
_GUI_LOADER = importlib.machinery.SourceFileLoader("auto_tester_gui_for_tests", _GUI_PATH)
_GUI_SPEC = importlib.util.spec_from_loader(_GUI_LOADER.name, _GUI_LOADER)
GUI = importlib.util.module_from_spec(_GUI_SPEC)
_GUI_LOADER.exec_module(GUI)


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


class OfflineSolidWalkGuiTests(unittest.TestCase):
    def test_walk_command_is_fixed_read_only_cli_with_individual_stops(self):
        with tempfile.TemporaryDirectory(prefix="bw_auto_walk_command_") as tmp:
            plan = os.path.join(tmp, "solid.json")
            with open(plan, "w", encoding="utf-8") as out:
                json.dump({"floors": [], "walls": []}, out)
            stops = GUI.parse_solid_walk_stops("-1,0,2 3.5,4,5")
            self.assertEqual(stops, [(-1.0, 0.0, 2.0), (3.5, 4.0, 5.0)])
            command = GUI.build_solid_walk_command(plan, "-1,0,2 3.5,4,5")
            self.assertEqual(command[-4], "--walk")
            self.assertEqual(command[-3], os.path.abspath(plan))
            self.assertEqual(command[-2], "--stops")
            self.assertEqual(command[-1], "-1,0,2 3.5,4,5")
            self.assertNotIn("--out", command)
            self.assertNotIn("--rebuild-solid", command)
            self.assertNotIn("--install", command)
            self.assertNotIn("--launch", command)

    def test_cli_walk_reports_each_leg_without_touching_plan_or_game(self):
        with tempfile.TemporaryDirectory(prefix="bw_auto_walk_cli_") as tmp:
            plan_path = os.path.join(tmp, "solid.json")
            plan = {"floors": [["L", 120.0 * i, 0.0, -21.0, 0.0, 0.0, 0.0] for i in range(5)],
                    "walls": []}
            with open(plan_path, "w", encoding="utf-8") as out:
                json.dump(plan, out)
            with open(plan_path, "rb") as source:
                before = hashlib.sha256(source.read()).hexdigest()
            report = GUI.run_solid_walk_check(plan_path, "0,0,0 240,0,0 480,0,0")
            with open(plan_path, "rb") as source:
                after = hashlib.sha256(source.read()).hexdigest()
            self.assertEqual(report["command_scope"], "offline_read_only_no_game_launch_or_install")
            self.assertFalse(report["live_walkability_verified"])
            self.assertEqual(len(report["legs"]), 2)
            self.assertTrue(all(row["ok"] for row in report["legs"]))
            self.assertEqual(before, after)
            self.assertEqual(os.listdir(tmp), ["solid.json"])

    def test_cli_walk_reports_a_blocked_leg_instead_of_hiding_it(self):
        with tempfile.TemporaryDirectory(prefix="bw_auto_walk_hole_") as tmp:
            plan_path = os.path.join(tmp, "solid.json")
            floors = [["L", 120.0 * i, 0.0, -21.0, 0.0, 0.0, 0.0] for i in range(5) if i != 2]
            with open(plan_path, "w", encoding="utf-8") as out:
                json.dump({"floors": floors, "walls": []}, out)
            report = GUI.run_solid_walk_check(plan_path, "0,0,0 480,0,0")
            self.assertEqual(report["exit_code"], 1)
            self.assertEqual(len(report["legs"]), 1)
            self.assertFalse(report["legs"][0]["ok"])
            self.assertFalse(report["live_walkability_verified"])

    def test_walk_rejects_bad_stops_before_subprocess(self):
        with tempfile.TemporaryDirectory(prefix="bw_auto_walk_invalid_") as tmp:
            plan_path = os.path.join(tmp, "solid.json")
            with open(plan_path, "w", encoding="utf-8") as out:
                json.dump({"floors": [], "walls": []}, out)
            for stops in ("0,0,0", "0,0,nan 1,2,3", "0,0,0 1,2"):
                with self.subTest(stops=stops), self.assertRaises(ValueError):
                    GUI.build_solid_walk_command(plan_path, stops)


class InputGateTests(unittest.TestCase):
    def test_points_fit_another_screen_of_the_same_shape(self):
        d = {"screen": [2560, 1440], "points": {"a": {"xy": [324, 572]}}}
        self.assertEqual(C.scale_points(d, (1920, 1080)), {"screen": [1920, 1080], "points": {"a": {"xy": [243, 429]}}})
        d = {"screen": [2560, 1440], "points": {"a": {"xy": [324, 572]}}}
        for wh in ((1080, 1920), (1920, 1200), (2560, 1440)):
            self.assertEqual(C.scale_points(d, wh)["screen"], [2560, 1440])

    """12-01 idle + foreground gate: pure decision logic + the wait loop with fakes (nothing real is read)"""
    CFG = {"idle_seconds": 120, "wait_poll_seconds": 0.05, "wait_timeout_seconds": 0.4,
           "require_landscape": True, "block_remote_session": True, "expected_screen": [2560, 1440]}
    G = ("cod25-cod.exe",)

    def gate(self, idle=300, front="cod25-cod.exe", wh=(2560, 1440), remote="", need=G, exp=(2560, 1440)):
        return C.input_gate(idle, front, wh, remote, self.CFG, need, exp)

    def test_ready(self):
        self.assertTrue(self.gate()[0])

    def test_user_active(self):
        ok, why = self.gate(idle=30)
        self.assertFalse(ok)
        self.assertIn("idle", why)
        self.assertFalse(self.gate(idle=None)[0])

    def test_idle_zero_disables(self):
        self.assertTrue(C.input_gate(0, "cod25-cod.exe", (2560, 1440), "", dict(self.CFG, idle_seconds=0),
                                     self.G, None)[0])

    def test_foreground(self):
        self.assertFalse(self.gate(front="chrome.exe")[0])
        self.assertTrue(self.gate(front="chrome.exe", need=None)[0])

    def test_portrait_and_size(self):
        ok, why = self.gate(wh=(900, 1600))
        self.assertFalse(ok)
        self.assertIn("portrait", why)
        self.assertFalse(self.gate(wh=(1920, 1080))[0])
        self.assertTrue(self.gate(wh=(1920, 1080), exp=None)[0])

    def test_remote(self):
        self.assertFalse(self.gate(remote="remote view running: remoting_desktop.exe")[0])

    def test_tracker_ignores_our_input(self):
        tr = C._InputTracker()
        tr.user_tick = 1000                 # user last touched at t=1000
        tr.windows.append((50000, 50100))   # we clicked at 50000..50100
        self.assertEqual(tr.user_idle_ms(50080, 60000), 59000)   # hit inside our window: ignored
        self.assertEqual(tr.user_idle_ms(55000, 60000), 5000)    # real user input after it
        self.assertEqual(C._tick_diff(5, 2 ** 32 - 5), 10)       # 49.7-day wrap

    def test_wait_then_open(self):
        s = C.Safety([])
        seq = iter([(10, "cod25-cod.exe", (2560, 1440), ""), (500, "cod25-cod.exe", (900, 1600), ""),
                    (500, "cod25-cod.exe", (2560, 1440), "")])
        s.probe = lambda need=None: next(seq)
        lines = []
        self.assertTrue(s.wait_input_ok(self.G, lines.append, cfg=self.CFG).startswith("ready"))
        self.assertEqual(len([ln for ln in lines if ln.startswith("waiting")]), 2)

    def test_wait_timeout_stops(self):
        s = C.Safety([])
        s.probe = lambda need=None: (5, "chrome.exe", (2560, 1440), "")
        with self.assertRaises(C.StopRun):
            s.wait_input_ok(self.G, None, cfg=self.CFG)
        self.assertIn("input gate", s.reason)


class MainMonitor(unittest.TestCase):
    def test_second_monitor_is_seen(self):
        self.assertFalse(C.on_main((-1920, 252, 0, 1332), (2560, 1440)))
        self.assertTrue(C.on_main((-8, -8, 2568, 1448), (2560, 1440)))



class OwnerPlayingModeTests(unittest.TestCase):
    """owner 12-06: background automation never interrupts the owner's own BO7 session"""

    def test_flag_on_blocks_every_run(self):
        self.assertIn("Owner Playing Mode is ON", C.owner_session_reason([], flag_on=True, launched=set()))

    def test_bo7_not_started_by_the_tester_is_the_owners(self):
        why = C.owner_session_reason([4242], flag_on=False, launched={1})
        self.assertIn("4242", why)
        self.assertIn("owner's session", why)

    def test_own_launch_or_no_game_may_run(self):
        self.assertIsNone(C.owner_session_reason([7], flag_on=False, launched={7}))
        self.assertIsNone(C.owner_session_reason([], flag_on=False, launched=set()))

    def test_flag_file_round_trip(self):
        with tempfile.TemporaryDirectory() as td:
            old = C.OWNER_PLAYING_FLAG
            C.OWNER_PLAYING_FLAG = os.path.join(td, "owner_playing.flag")
            try:
                C.set_owner_playing(True, "test")
                self.assertTrue(C.owner_playing_on())
                C.set_owner_playing(False)
                self.assertFalse(C.owner_playing_on())
            finally:
                C.OWNER_PLAYING_FLAG = old


class LiveAuthTests(unittest.TestCase):
    """owner 12-06 08:10: 'PC inactivity alone does not override owner authorization for game testing'"""

    def test_missing_file_means_no_live_test(self):
        old = C.LIVE_AUTH_FILE
        C.LIVE_AUTH_FILE = os.path.join(tempfile.gettempdir(), "bw_no_such_auth_%d.json" % os.getpid())
        try:
            why = C.live_auth_reason()
            self.assertIn("an idle PC is not permission", why)
        finally:
            C.LIVE_AUTH_FILE = old

    def test_expired_or_not_owner_is_refused(self):
        self.assertIn("expired", C.live_auth_reason(now=200, auth={"by": "owner", "until": 100}))
        self.assertIn("not given by the owner", C.live_auth_reason(now=50, auth={"by": "claude", "until": 100}))
        self.assertIn("unreadable", C.live_auth_reason(now=50, auth={"by": "owner", "until": "soon"}))

    def test_valid_owner_grant_allows_and_revoke_removes(self):
        with tempfile.TemporaryDirectory() as td:
            old = C.LIVE_AUTH_FILE
            C.LIVE_AUTH_FILE = os.path.join(td, "auth.json")
            try:
                d = C.grant_live_auth(1, "owner said: test now")
                self.assertIsNone(C.live_auth_reason())
                self.assertLessEqual(d["until"] - time_now(), 3600 + 5)
                C.revoke_live_auth()
                self.assertIsNotNone(C.live_auth_reason())
            finally:
                C.LIVE_AUTH_FILE = old

    def test_grant_is_capped_at_24_hours(self):
        with tempfile.TemporaryDirectory() as td:
            old = C.LIVE_AUTH_FILE
            C.LIVE_AUTH_FILE = os.path.join(td, "auth.json")
            try:
                d = C.grant_live_auth(500, "x")
                self.assertLessEqual(d["until"] - time_now(), 24 * 3600 + 5)
            finally:
                C.LIVE_AUTH_FILE = old


def time_now():
    import time
    return time.time()


if __name__ == "__main__":
    unittest.main()
