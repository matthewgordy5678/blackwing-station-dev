"""map_live_results: replay the real Barn data + a synthetic new-format log, live tail with truncation, fix_walls.
Run: py -3.12 -m unittest tests.test_map_live_results  (from tools)  - offline, temp files only."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import map_live_results as LR  # noqa: E402

REAL_DBG = os.path.join(LR.DBG_DIR, "bw_barn_kowakujo_100clear_draft.json")
REAL_PROJ = os.path.join(os.environ.get("TEMP", ""), "claude", "9519414f725d5b3e", "aa99cf6d-e697-4267-ba32-6720000f2c8f",
                         "scratchpad", "barn_test", "bw_barn_kowakujo_100clear_draft.json")
K = "bw_barn_kowakujo_100clear_draft"

NEW_LOG = """---- pid 111
k1 mod: blackwing status: loaded (92 status dvars every 2 s, max 400 lines)
k1 mod: in-match loop running
k1 mod: blackwing status: geo_%(k)s_st = selftest: walls, stop 1 of 5, tested 2, 0 free
k1 mod: blackwing status: geo_%(k)s_dbg = geo %(k)s selftest_walls: 1 of 2 wall tiles stop a player push (jump check 0/1 held (over: e0_b60)): [e0_b37 58x41x144 yaw 0 mid-ground 55 push 370/370]<start off 0, path passes 9 from the tile middle, tile at -4495 -19948 79, feet z 37>{src -396 -18831 clone #1, 1 live then, 30 live now}=FAILS(solid() again: 365) [e0_b60 58x41x144 yaw 0 mid-ground 60 push 60/360]<start off 0, path passes 9 from the tile middle, tile at -4300 -21500 80, feet z 20>{src -396 -18831 clone #2, 2 live then, 30 live now}=BLOCKS(jump Fail: over, peak 30 vs top)
k1 mod: blackwing status: geo_%(k)s_dbg = geo %(k)s selftest_badspots: tiles that let the player through at: e0_b37 @ -4495 -19948;
k1 mod: blackwing status: geo_%(k)s_dbg = unstuck 3: zombie (rescue 1 of 3) from 900 to 120 from the nearest player
k1 mod: blackwing status: geo_%(k)s_dbg = zspawn 7: room spawn 2 (300 from the nearest player, quality 3 of 3), 0 left alone
k1 mod: blackwing status: geo_%(k)s_st = selftest: walls 1/2 blocked, door none, pad none, nav rooms 1/1; walls 1/2 blocked (fail: e0_b37 x1); jump 0/1 held (over: e0_b60); doorway Fail (closed by our walls: e0_b92 ; 10/80)
k1 mod: back from a match
CRASH code c0000005 at 7ff709f0dbce (cod25-cod.exe+94dbce) addr 1533aa300f8
""" % {"k": K}


@unittest.skipUnless(os.path.isfile(REAL_PROJ), "external Barn fixture not present on this machine")
class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mlr_")
        self.proj = os.path.join(self.tmp, K + ".json")
        shutil.copy(REAL_PROJ, self.proj)
        self.log = os.path.join(self.tmp, "poi_reg.log")
        self.dbg = os.path.join(self.tmp, K + ".json.dbg")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_transform_roundtrip(self):
        f = LR.Frame({"anchor_bo3": [10, 20, 0], "anchor_bo7": [-100, 50, 16], "yaw": 37})
        p = f.to_project(*f.to_bo7(123.0, -456.0, 7.0))
        self.assertAlmostEqual(p[0], 123.0, 0)
        self.assertAlmostEqual(p[1], -456.0, 0)
        self.assertAlmostEqual(p[2], 7.0, 0)

    def test_replay_real(self):
        shutil.copy(LR.LOG_FILE, self.log)
        shutil.copy(REAL_DBG, self.dbg)
        evs = []
        r = LR.collect_results(self.proj, self.log, self.dbg, on_event=evs.append)
        self.assertEqual(evs[0]["type"], "log_start")
        self.assertEqual(r["summary"]["walls_blocked"], 1)
        self.assertEqual(r["summary"]["walls_tested"], 4)
        fails = [t for t in r["tiles"] if t["result"] == "FAILS"]
        self.assertEqual(len(fails), 3)
        self.assertTrue(all(t["wall"] == "e0_b37" for t in fails))
        self.assertEqual([b["pos"][:2] for b in r["badspots"]][0], [3219.0, 777.0])
        rep = LR.fix_walls(self.proj, r, dry_run=True, log=lambda *a: None)
        self.assertIn("e0_b37", rep["walls"])
        self.assertFalse(rep["written"])
        self.assertFalse(os.path.exists(os.path.splitext(self.proj)[0] + "_wallfix.json"))

    def test_replay_new_format_and_fix(self):
        with open(self.log, "w") as f:
            f.write(NEW_LOG)
        evs = []
        r = LR.collect_results(self.proj, self.log, self.dbg + ".none", on_event=evs.append)
        types = [e["type"] for e in evs]
        for t in ("match_start", "match_end", "crash", "unstuck", "zspawn", "jump", "badspot", "selftest_progress",
                  "selftest_summary", "wall_tile"):
            self.assertIn(t, types)
        s = r["summary"]
        self.assertEqual(s["fail_boxes"], {"e0_b37": 1})
        self.assertEqual(s["jump"]["over"], ["e0_b60"])
        self.assertEqual(s["doorway"]["result"], "Fail")
        self.assertEqual(s["doorway"]["boxes"], ["e0_b92"])
        self.assertEqual(r["unstuck"]["n"], 3)
        self.assertEqual(r["zspawn"]["n"], 7)
        self.assertEqual(r["tiles"][1]["jump"]["peak"], 30)
        # proven class on the host -> switch_source + raise_top, copy written
        ws_dir = os.path.join(self.tmp, "ws")
        os.makedirs(ws_dir)
        with open(os.path.join(ws_dir, "zm_sat_hornet.json"), "w") as f:
            json.dump({"classes": {"58x41x144": {"status": "proven", "best": "100 200 0"}}}, f)
        old, LR.WALL_SOURCES = LR.WALL_SOURCES, ws_dir
        real_ws = LR._wall_sources
        LR._wall_sources = lambda h: json.load(open(os.path.join(ws_dir, h + ".json")))
        try:
            rep = LR.fix_walls(self.proj, r, dry_run=False, log=lambda *a: None)
        finally:
            LR.WALL_SOURCES, LR._wall_sources = old, real_ws
        kinds = {w: [a["kind"] for a in v["actions"]] for w, v in rep["walls"].items()}
        self.assertEqual(kinds["e0_b37"], ["switch_source"])
        self.assertEqual(kinds["e0_b60"], ["raise_top"])
        self.assertEqual(kinds["e0_b92"], ["doorway_closed"])
        self.assertEqual(rep["store"], {K + "_src_58x41x144": "100 200 0"})
        self.assertTrue(rep["written"])
        new = json.load(open(rep["out"]))
        b60 = [w for w in new["walls"] if w["id"] == "e0_b60"][0]
        self.assertEqual(b60["band"][1], 148.0 + 70.0)          # peak 30 + pad 40
        orig = json.load(open(self.proj))
        self.assertEqual([w for w in orig["walls"] if w["id"] == "e0_b60"][0]["band"][1], 148.0)

    def test_live_tail_truncation(self):
        lines = NEW_LOG.splitlines(True)
        with open(self.log, "w") as f:
            f.writelines(lines[:2])
        evs = []
        w = LR.LiveWatcher(self.proj, on_event=evs.append, log_path=self.log, dbg_path=self.dbg + ".none",
                           interval=0.05).start(from_start=False)
        try:
            with open(self.log, "a") as f:
                f.writelines(lines[2:4])
            self._wait(lambda: any(e["type"] == "selftest_progress" for e in evs))
            self.assertFalse(any(e["type"] == "log_start" for e in evs))   # skipped the old part
            with open(self.log, "w") as f:                                   # BO7 restart: new, shorter file
                f.write("---- pid 222\nk1 mod: in-match loop running\n")
            self._wait(lambda: any(e["type"] == "log_start" and e["pid"] == "222" for e in evs))
            self.assertTrue(any(e["type"] == "log_reset" for e in evs))
        finally:
            w.stop()
        self.assertFalse(w.running())

    def _wait(self, cond, t=5.0):
        end = time.time() + t
        while time.time() < end and not cond():
            time.sleep(0.05)
        self.assertTrue(cond())


if __name__ == "__main__":
    unittest.main()
