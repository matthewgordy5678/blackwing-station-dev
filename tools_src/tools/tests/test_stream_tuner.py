"""stream_tuner: parse sample status lines, summary (headroom, waits, never fit), host attribution, log-copy dedupe,
calibrate / recommend / apply on the real Kino project when it is there (no calibration file written, copy in TEMP).
Run: py -3.12 -m unittest tests.test_stream_tuner  (from tools)  - offline."""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import stream_tuner as ST  # noqa: E402

K = "imp_kino_lf_v2"
S = "k1 mod: blackwing status: geo_%s_dbg = geo %s " % (K, K)
L = "k1 mod: blackwing status: geo_look_giant_fb_lf_dbg = look giant_fb_lf "
LOG = [
    "---- pid 38600",
    S + "init: 2169 tile rows in 92 rooms, 14 doors",
    "k1 mod: blackwing menu: computers: k1 rooms: blackwing map: not this map (mapname '', level.script 'zm_sat_firefly', needs zm_sat_ruby) - idle",
    L + "build: r18_lm: 2 of 2 props, 0 failed; live 2, map entities 675",
    S + "wait: room r05 (264 away, radius 600) needs 40 entities, 11 free under the work cap 740 (waiting: every loaded room is inside the radius or held under 10 s)",
    S + "wait: room r05 (264 away, radius 600) needs 40 entities, 11 free under the work cap 740 (waiting: every loaded room is inside the radius or held under 10 s)",
    L + "build: r06_lm: 5 of 5 props, 0 failed; live 10, map entities 682",
    S + "evict: room 85 (outside the radius) streamed out to make space for room r44",
    S + "room.r44: spawned 23 of 23 tiles, 0 without a brush class; live tiles 78, map entities 710",
    S + "room.r05: spawned 40 of 40 tiles, 0 without a brush class; live tiles 163, map entities 722  [last line for this dvar]",
    S + "wait: room r42_1 (275 away, radius 600) needs 36 entities, 13 free under the work cap 740 (waiting: every loaded room is inside the radius or held under 10 s)",
    S + "wait: room r03 needs 9 entities, 5 free under the work cap 740 (waiting, nothing to evict)",
    S + "idle: no room to build: 8 loaded, nearest room r00 53 away (radius 600), player 0 at 13917 -6174 (304 from the anchor)",
    "k1 mod: blackwing status: geo_%s_st = selftest: walls, stop 2 of 5, tested 1, 29 free" % K,
    "k1 mod: blackwing status: geo_imp_other_dbg = geo imp_other room.r01: spawned 5 of 5 tiles, 0 without a brush class; live tiles 5, map entities 600",
]


class ParseTest(unittest.TestCase):
    def setUp(self):
        self.packs, _seq, _h = ST.parse_lines(LOG, log="t.log")
        for p in self.packs.values():
            ST._summarise(p)
        self.p = self.packs[K]

    def test_events(self):
        p = self.p
        self.assertEqual(p["init"], {"tiles": 2169, "rooms": 92, "doors": 14})
        self.assertEqual(len(p["waits"]), 3)                    # the repeated status line is read once
        w = p["waits"][0]
        self.assertEqual((w["room"], w["dist"], w["radius"], w["need"], w["free"], w["work_cap"]), ("r05", 264, 600, 40, 11, 740))
        self.assertEqual(p["waits"][2]["room"], "r03")
        self.assertIsNone(p["waits"][2]["radius"])
        self.assertEqual(p["evicts"][0]["room"], "85")
        self.assertEqual(p["evicts"][0]["for_room"], "r44")
        self.assertEqual([(s["room"], s["total"], s["live_tiles"], s["map_entities"]) for s in p["spawns"]],
                         [("r44", 23, 78, 710), ("r05", 40, 163, 722)])
        self.assertEqual(p["idles"][0]["nearest"], "r00")
        self.assertEqual(p["selftest_free"][0]["free"], 29)
        self.assertEqual(p["radius"], 600)

    def test_summary(self):
        s = self.p["summary"]
        self.assertEqual(s["min_headroom"], 5)
        self.assertEqual(s["max_headroom"], 30)                 # 740 - 710
        self.assertEqual(s["max_entities"], 735)
        self.assertEqual([n["room"] for n in s["never_fit"]], ["r42_1", "r03"])   # r05 streamed in after its wait
        self.assertEqual(s["never_fit"][0]["max_free"], 13)

    def test_host_and_look(self):
        self.assertEqual(self.p["host"], "zm_sat_firefly")     # the level.script line comes after init
        lk = self.packs["giant_fb_lf"]
        self.assertEqual(lk["kind"], "look")
        self.assertEqual([e["live"] for e in lk["look_live"]], [2, 10])
        parsed = {"packs": self.packs}
        seq = self.p["spawns"][0]["seq"]
        self.assertEqual(ST._look_live_at(parsed, seq, "t.log", "zm_sat_firefly"), 10)

    def test_key_filter(self):
        packs, _s, _h = ST.parse_lines(LOG, key=K, log="t.log")
        self.assertNotIn("imp_other", packs)
        self.assertIn("giant_fb_lf", packs)                     # look packs kept: they count against the budget

    def test_copy_dedupe(self):
        d = tempfile.mkdtemp()
        try:
            a, b = os.path.join(d, "poi_reg.log"), os.path.join(d, "poi_1201_38600.log")
            with open(a, "w", encoding="utf-8") as f:
                f.write("\n".join(LOG) + "\n")
            with open(b, "w", encoding="utf-8") as f:
                f.write("\n".join(LOG[:6]) + "\n")
            parsed = ST.parse([b, a])
            self.assertEqual(parsed["logs"], [a])               # same pid: the longer copy only
            self.assertEqual(len(parsed["packs"][K]["waits"]), 3)
        finally:
            shutil.rmtree(d, ignore_errors=True)


class ScoreTest(unittest.TestCase):
    def test_score(self):
        res = {"radius": 300, "peak": 800, "fixed": {"total": 550},
               "cells": {(0, 0): {"tiles": 100, "look": 0, "live": 650}, (0, 1): {"tiles": 250, "look": 0, "live": 800}}}
        sc = ST._score(res, 560, 1.0, 740, 40)
        self.assertEqual(sc["min"], -70)
        self.assertAlmostEqual(sc["starved"], 0.5)
        sc2 = ST._score(res, None, 1.0, 740, 40)                # no calibration: the estimate as is
        self.assertEqual(sc2["min"], -60)


@unittest.skipUnless(os.path.isfile(os.path.join(ST.M.MAPS_DIR, K + ".json")), "Kino project not here")
class KinoTest(unittest.TestCase):
    def test_calibrate_recommend_apply(self):
        packs, _s, _h = ST.parse_lines(LOG, log="t.log")
        for p in packs.values():
            ST._summarise(p)
        parsed = {"logs": ["t.log"], "packs": packs}
        cal = ST.calibrate(K, parsed, save=False)
        e = cal["packs"][K]
        self.assertEqual(e["samples"], 2)
        self.assertEqual(e["overhead"]["min"], 722 - 163 - 10)  # look-alike props (10 live) taken out
        self.assertEqual(e["tile_ratio"], 1.0)                  # r05 40 / r44 23 / r42_1 36 match the plan
        self.assertIn("r40_1", e["evicted_rooms"])              # room index 85 -> id
        rec = ST.recommend(K, calibration=cal, apply=False)
        self.assertIn(rec["settings"]["radius"], (600, 450, 300))
        self.assertLessEqual(rec["settings"]["radius"], rec["now"]["radius"])
        d = tempfile.mkdtemp()
        try:
            rec = ST.recommend(K, calibration=cal, apply=True, out_dir=d, log=lambda *_: None)
            with open(rec["applied"]["path"], encoding="utf-8") as f:
                cp = json.load(f)
            self.assertEqual(cp["map"], K + "_st")
            self.assertEqual(cp["budget"]["radius"], rec["settings"]["radius"])
            self.assertEqual(cp["budget"]["stream_tuner"]["from"], K)
        finally:
            shutil.rmtree(d, ignore_errors=True)
        with self.assertRaises(SystemExit):                     # never over the original
            ST.apply_copy(ST._load(K)[0], rec, out=os.path.join(ST.M.MAPS_DIR, K + ".json"), log=lambda *_: None)


if __name__ == "__main__":
    unittest.main()
