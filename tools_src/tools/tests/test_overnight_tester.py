"""overnight_tester: log parsing + verdicts on fake poi_reg.log text (real line format), report files, resume after a
stop. Offline: temp folders only, BO7 / the runner / map_import are faked.
Run: py -3.12 -m unittest tests.test_overnight_tester  (from tools)"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import overnight_tester as OT  # noqa: E402
import bo7_test_runner as TR  # noqa: E402
import auto_tester_core as C  # noqa: E402
import bw_paths  # noqa: E402

K = "imp_tantive_lf_v2"
FAIL_LOG = """---- pid 4242
cfwd: carry-forward off in the launcher
lobby: private party down
lobby: private party started
k1 mod: blackwing status: loaded (92 status dvars every 2 s, max 400 lines)
k1 mod: in-match loop running
k1 mod: blackwing status: geo_%(k)s_st = selftest: walls, stop 1 of 5, tested 2, 0 free
k1 mod: blackwing status: geo_%(k)s_dbg = zspawn 12: room spawn 2 (300 from the nearest player, quality 3 of 3), 0 left alone
k1 mod: blackwing status: geo_%(k)s_dbg = unstuck 4: zombie (rescue 1 of 3) from 900 to 120 from the nearest player
k1 mod: blackwing status: geo_other_key_st = selftest: walls 9/9 blocked, door Pass, pad Pass, nav rooms 3/3
k1 mod: blackwing status: geo_%(k)s_st = selftest: walls 3/5 blocked, door Pass, pad none, nav rooms 4/4; walls 3/5 blocked (fail: iw19 x1, e0_b37 x1); jump 1/2 held (over: e0_b60); doorway Fail (closed by our walls: e0_b92 ; 10/80)
""" % {"k": K}
PASS_LOG = """---- pid 5151
k1 mod: in-match loop running
k1 mod: blackwing status: geo_%(k)s_dbg = zspawn 3: room spawn 1
k1 mod: blackwing status: geo_%(k)s_st = selftest: walls 6/6 blocked, door Pass, pad Pass, nav rooms 5/5; jump 2/2 held; doorway Pass (open 80/80)
""" % {"k": K}
CRASH_LOG = """---- pid 6161
k1 mod: in-match loop running
k1 mod: blackwing status: geo_%(k)s_st = selftest: walls, stop 1 of 5, tested 0, 0 free
CRASH code c0000005 at 7ff709f0dbce (cod25-cod.exe+94dbce) addr 1533aa300f8
""" % {"k": K}
ENTRY = {"key": K, "title": "Tantive IV", "bo7map": "zm_sat_mantis", "host": "Paradox", "project": None,
         "mode": "solo", "row": 3, "arena": None, "skip": None}


class Parse(unittest.TestCase):
    def test_fail_log(self):
        p = OT.parse_map_log(FAIL_LOG, K)
        self.assertEqual(p["pid"], 4242)
        self.assertTrue(p["in_match"])
        self.assertEqual((p["zspawn"], p["unstuck"]), (12, 4))
        self.assertEqual(p["lobby_fail"], 1)
        self.assertEqual(p["summary"]["walls_blocked"], 3)
        self.assertEqual(p["summary"]["fail_boxes"], {"iw19": 1, "e0_b37": 1})
        v, issues = OT.judge(ENTRY, {"match": "match", "end": "self-test done", "attempts": 1}, p)
        self.assertEqual(v, "FAIL")
        self.assertIn("walls 3/5 blocked (fail: e0_b37 x1, iw19 x1)", issues)
        self.assertTrue(any(i.startswith("jump 1/2") for i in issues))
        self.assertTrue(any(i.startswith("doorway Fail") for i in issues))

    def test_other_key_not_mixed_in(self):
        p = OT.parse_map_log(FAIL_LOG, "other_key")
        self.assertEqual(p["summary"]["walls_tested"], 9)
        self.assertIsNone(p["zspawn"])

    def test_pass_log(self):
        p = OT.parse_map_log(PASS_LOG, K)
        row = OT.map_row(ENTRY, {"match": "match", "end": "self-test done", "attempts": 1}, p)
        self.assertEqual(row["verdict"], "PASS", row["issues"])
        self.assertEqual((row["walls"], row["jump"], row["doorway"], row["nav"], row["zspawn"]),
                         ("6/6", "2/2", "Pass", "5/5", 3))

    def test_crash_and_lobby(self):
        p = OT.parse_map_log(CRASH_LOG, K)
        v, issues = OT.judge(ENTRY, {"match": "match", "end": "CRASH (Crash handler)", "attempts": 1}, p)
        self.assertEqual(v, "FAIL")
        self.assertTrue(issues[0].startswith("crash"))
        p = OT.parse_map_log("---- pid 1\nlobby: private party down\n", K)
        v, issues = OT.judge(ENTRY, {"match": "lobby_fail", "end": "no match", "attempts": 2}, p)
        self.assertEqual(v, "WARN")
        self.assertIn("lobby failed twice", issues[0])
        v, _ = OT.judge(dict(ENTRY, skip="no row"), {}, p)
        self.assertEqual(v, "SKIP")


class ReportAndResume(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ovn_")
        self.saved = (bw_paths.logs, bw_paths.backups, C.game_pids, TR.make_plan, TR.run, OT.bundle_info)
        bw_paths.logs = lambda: os.path.join(self.tmp, "logs")
        bw_paths.backups = lambda: os.path.join(self.tmp, "bk")
        C.game_pids = lambda: []
        OT.bundle_info = lambda name: {"_path": "fake/bundle.json", "packs": [
            {"key": "k_a", "title": "A", "bo7map": "zm_sat_mantis", "bo7_title": "Paradox"},
            {"key": "k_b", "title": "B", "bo7map": "zm_sat_hornet", "bo7_title": "Kowakujo"},
            {"key": "k_c", "title": "C", "bo7map": "zm_sat_firefly", "bo7_title": "Ashes"}]}
        self.saved_reports = OT.REPORTS
        OT.REPORTS = os.path.join(self.tmp, "reports")   # never the real data\\autotest\\reports (12-02)
        self.calls = []
        self.stop_at = None
        TR.make_plan = lambda **kw: dict(kw, backup=os.path.join(self.tmp, "bk", kw["key"]))
        TR.run = self.fake_run

    def tearDown(self):
        OT.REPORTS = self.saved_reports
        (bw_paths.logs, bw_paths.backups, C.game_pids, TR.make_plan, TR.run, OT.bundle_info) = self.saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fake_run(self, plan, dry_run=True, log=print, safety=None, on_shot=None, launch_authorized=False):
        key = plan["key"]
        self.calls.append(key)
        os.makedirs(plan["out"], exist_ok=True)
        if key == self.stop_at:
            safety.stop("Esc held for 2 s")
            return {"verdict": "STOPPED", "match": "match", "end": "", "stopped": True, "error": "STOPPED: Esc",
                    "shots": []}
        with open(os.path.join(plan["out"], "poi_reg.log"), "w", encoding="utf-8") as f:
            f.write(PASS_LOG.replace(K, key) if key != "k_b" else FAIL_LOG.replace(K, key))
        return {"verdict": "PASS", "match": "match", "end": "self-test done", "attempts": 1,
                "shots": [os.path.join(plan["out"], "shot_0060.png")]}

    def test_stop_then_resume(self):
        cfg = OT.config(bundle="fake", after="keep")
        rd = os.path.join(self.tmp, "reports")
        self.stop_at = "k_b"
        rep = OT.run(cfg, dry_run=False, log=lambda s: None, safety=C.Safety(overlays=[]), report_dir=rd,
                     launch_authorized=True)
        self.assertFalse(rep["finished"])
        self.assertEqual(self.calls, ["k_a", "k_b"])
        st = json.load(open(OT.state_path("fake"), encoding="utf-8"))
        self.assertEqual(st["current"], None)
        self.assertEqual(st["attempts"]["k_b"], 0)          # a STOP is not counted against the map
        self.assertEqual([r["key"] for r in st["report"]["maps"]], ["k_a"])
        # resume: k_a done; k_b (stopped) is run again, then k_c
        self.stop_at = None
        self.calls = []
        rep2 = OT.run(cfg, dry_run=False, log=lambda s: None, safety=C.Safety(overlays=[]), report_dir=rd,
                      launch_authorized=True)
        self.assertTrue(rep2["finished"])
        self.assertEqual(rep2["run_id"], rep["run_id"])
        self.assertEqual(self.calls, ["k_b", "k_c"])
        verdicts = {r["key"]: r["verdict"] for r in rep2["maps"]}
        self.assertEqual(verdicts, {"k_a": "PASS", "k_b": "FAIL", "k_c": "PASS"})
        md = open(os.path.join(rd, "overnight_%s.md" % rep2["date"]), encoding="utf-8").read()
        self.assertIn("| k_a |", md)
        self.assertIn("shot_0060.png", md)
        self.assertIn("iw19 x1", md)
        self.assertIn("2 PASS, 0 WARN, 1 FAIL (B walls 3/5 blocked)", rep2["summary_line"])
        # a finished run is not resumed
        self.assertIsNone(OT.load_state("fake", ["k_a", "k_b", "k_c"]))

    def test_interrupted_twice_is_fail(self):
        cfg = OT.config(bundle="fake", after="keep", maps="k_a")
        rep = {"run_id": "x", "date": "2026-12-01", "bundle": "fake", "started": "-", "maps": [], "cfg": cfg,
               "finished": False, "dry_run": False}
        st = {"bundle": "fake", "keys": ["k_a"], "started_ts": __import__("time").time(), "attempts": {"k_a": 2},
              "current": "k_a", "report": rep}
        OT.save_state(st)
        rep2 = OT.run(cfg, dry_run=False, log=lambda s: None, safety=C.Safety(overlays=[]),
                      report_dir=os.path.join(self.tmp, "r"), launch_authorized=True)
        self.assertEqual(self.calls, [])
        self.assertEqual(rep2["maps"][0]["verdict"], "FAIL")

    def test_budget_skip(self):
        cfg = OT.config(bundle="fake", after="keep", hours=0.1)
        rep = OT.run(cfg, dry_run=False, log=lambda s: None, safety=C.Safety(overlays=[]),
                     report_dir=os.path.join(self.tmp, "r"), launch_authorized=True)
        self.assertEqual(self.calls, [])
        self.assertTrue(all(r["verdict"] == "SKIP" for r in rep["maps"]))


class Walls(unittest.TestCase):
    def test_hosts_and_done(self):
        info = {"packs": [{"key": "a", "bo7map": "zm_sat_mantis"}, {"key": "b", "bo7map": "zm_sat_mantis"},
                          {"key": "c", "bo7map": "zm_sat_hornet"}]}
        self.assertEqual(OT.wall_hosts(info, OT.config()), {"zm_sat_mantis": ["a", "b"], "zm_sat_hornet": ["c"]})
        self.assertEqual(OT.wall_hosts(info, OT.config(maps="c")), {"zm_sat_hornet": ["c"]})
        tmp = tempfile.mkdtemp(prefix="ovw_")
        saved = bw_paths.kronos
        try:
            bw_paths.kronos = lambda: tmp
            self.assertIsNone(OT._wpc_done("zm_sat_hornet", 0, "k1 mod: blackwing status: bw_wpc_st = R 3 zm_sat_hornet running"))
            self.assertTrue(OT._wpc_done("zm_sat_hornet", 0, "k1 mod: blackwing status: bw_wpc_st = R 3 zm_sat_hornet DONE 12 rows"))
            os.makedirs(os.path.join(tmp, "bw_wpc"))
            with open(os.path.join(tmp, "bw_wpc", "zm_sat_mantis.json"), "w") as f:
                json.dump({"values": {"done": "1", "run": "4"}}, f)
            self.assertIn("done=1", OT._wpc_done("zm_sat_mantis", 0, ""))
        finally:
            bw_paths.kronos = saved
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
