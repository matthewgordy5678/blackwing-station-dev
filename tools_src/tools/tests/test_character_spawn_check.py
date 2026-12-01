#!/usr/bin/env python3
"""Tests for character_spawn_check.py.

Runs on synthetic fixtures by default. The real-roster section runs
only when BW_SPAWN_ROSTER points at a directory holding
characters.json + hero_bodies.json (+ optional review files) -- it
SKIPs cleanly without it (no repo data on this machine).
"""
import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import character_spawn_check as csc  # noqa: E402

FIX = os.path.join(HERE, "fixtures")


def _hero(idx, name, skin="", body="", score="", hero_cat=""):
    return {"idx": idx, "name": name, "skin": skin, "body": body,
            "body_score_raw": score, "hero_cat": hero_cat, "bo3_id": ""}


def _write_roster(path, heroes):
    data = {"about": "fixture", "version": "1", "blocks": [], "heroes": []}
    for h in heroes:
        row = {"idx": h["idx"], "name": h["name"], "cap": h["name"][:12],
               "era": 6, "img": "", "side": "LIGHT", "perk": "P",
               "desc": "d", "grp": 0}
        if h["skin"]:
            row["bo7_skin"] = h["skin"]
        data["heroes"].append({"idx": h["idx"], "row": row,
                               "sig": None, "outfits": None,
                               "body": h["body"] or None,
                               "body_score": h["body_score_raw"],
                               "era_pick": None, "bo3_era_pick": None,
                               "voice": None, "bo3_id": h["bo3_id"] or None})
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)


def _fixture_heroes():
    return [
        _hero(0, "RANDOM"),  # skipped, not a hero
        _hero(1, "KHEM VAL (SWTOR)", skin="sat_x_skin", body="body_c_x",
              score="40"),
        _hero(2, "HEADLESS ONE", skin="sat_y_skin",
              body="c_sat_zmb_shade_body_headless", score="70"),
        _hero(3, "ANAKIN SKYWALKER", skin="sat_z_skin",
              body="c_sat_zmb_hornet_zombie_male_robe_brown", score="86"),
        _hero(4, "ZOMBIE JOE", skin="sat_w_skin",
              body="c_sat_zmb_farm_zombie_shirtless_male", score="54"),
        _hero(5, "RAKGHOUL (KOTOR)", body="c_t10_zmb_ghoul_body",
              score="map-safe creature (skins tool)", hero_cat="creature"),
        _hero(6, "GOOD HERO", skin="sat_g_skin",
              body="body_c_sat_usa_pl_jill_base", score="94"),
        _hero(7, "NO LOOK", score=""),
        _hero(8, "LOW ZOMBIE", skin="sat_h_skin",
              body="c_sat_zmb_cosmo_zombie_technician_tan", score="43"),
    ]


class TestFlags(unittest.TestCase):
    def test_zombie_and_headless(self):
        self.assertTrue(csc.is_zombie_body("c_sat_zmb_farm_zombie_male"))
        self.assertTrue(csc.is_zombie_body("c_t10_zmb_ghoul_body"))
        self.assertFalse(csc.is_zombie_body("body_c_sat_usa_pl_jill_base"))
        self.assertFalse(csc.is_zombie_body(""))
        self.assertTrue(csc.is_headless_body("c_sat_zmb_shade_body_headless"))
        self.assertFalse(csc.is_headless_body("body_c_sat_usa_pl_jill_base"))

    def test_parse_body_score(self):
        self.assertEqual(csc.parse_body_score("86")[0], 86)
        self.assertEqual(csc.parse_body_score("")[0], None)
        self.assertEqual(csc.parse_body_score("map-safe creature")[0], None)
        self.assertEqual(csc.parse_body_score("150")[0], 100)
        self.assertEqual(csc.confidence_band(40), "low")
        self.assertEqual(csc.confidence_band(94), "strong")
        self.assertEqual(csc.confidence_band(None), "none")


class TestAssess(unittest.TestCase):
    def test_route_and_flags(self):
        a = csc.assess(_hero(1, "X", skin="s", body="b", score="40"))
        self.assertEqual(a["score"], 40)
        self.assertIn("low_confidence", a["flags"])
        a = csc.assess(_hero(2, "X", skin="s",
                             body="c_sat_zmb_shade_body_headless", score="70"))
        self.assertIn("headless_body", a["flags"])
        a = csc.assess(_hero(5, "RAKGHOUL (KOTOR)",
                             body="c_t10_zmb_ghoul_body",
                             score="map-safe creature (skins tool)",
                             hero_cat="creature"))
        self.assertNotIn("zombie_body", a["flags"])  # creature: right look
        self.assertIsNone(a["score"])
        a = csc.assess(_hero(7, "NO LOOK", score=""))
        self.assertIn("no_skin", a["flags"])
        self.assertIn("no_look", a["flags"])
        self.assertEqual(csc.expected_route(a, "", ""), "none")
        self.assertEqual(csc.expected_route(a, "skin", "body"), "skin")
        self.assertEqual(csc.expected_route(a, "", "body"), "body")


class TestBuild(unittest.TestCase):
    def setUp(self):
        self.heroes = csc.load_characters_json(
            os.path.join(FIX, "characters.json")) \
            if os.path.exists(os.path.join(FIX, "characters.json")) else None

    def test_fixture_ordering_and_dedupe(self):
        with tempfile.TemporaryDirectory() as td:
            rp = os.path.join(td, "characters.json")
            _write_roster(rp, _fixture_heroes())
            heroes = csc.load_characters_json(rp)
            self.assertEqual(len(heroes), 8)  # RANDOM (idx 0) skipped
            entries, summary = csc.build_checklist(
                heroes, {}, reskin={3: "sat_new_skin"}, bodies_fix={},
                zombie_sample=3, controls=1)
            by_prio = {}
            for e in entries:
                by_prio.setdefault(e["priority"], []).append(e["idx"])
            # P1 below-50 first, worst score first: 43 then 40? No --
            # sorted by (score, idx): 40 (idx1) then 43 (idx8).
            self.assertEqual(by_prio["below_50"], [1, 8])
            self.assertEqual(by_prio["headless"], [2])
            self.assertEqual(by_prio["reskinned"], [3])
            # zombie sample: lowest scores first (43, 54, 86); idx 8 is
            # already in below_50 and idx 3 in reskinned, so only idx 4
            # is new here -- and the sample already contains Anakin
            # (idx 3), so no forced swap happens.
            self.assertEqual(by_prio["zombie_sample"], [4])
            self.assertEqual(by_prio["creature"], [5])
            self.assertEqual(by_prio["control"], [6])
            # idx 7 (no look) is on no priority list -- it is not a
            # worst-case hero and not a control; it is not lost, it is
            # simply not selected for the check.
            self.assertNotIn(7, [e["idx"] for e in entries])
            # check_no is sequential and entries are worst-first.
            self.assertEqual([e["check_no"] for e in entries],
                             list(range(1, len(entries) + 1)))
            self.assertEqual(entries[0]["idx"], 1)
            # merged f1: the roster (sat_z_skin) differs from the review's pick
            # (sat_new_skin) -> the INSTALLED skin is checked, flagged as differing.
            e3 = [e for e in entries if e["idx"] == 3][0]
            self.assertEqual(e3["expected_skin"], "sat_z_skin")
            self.assertIn("skins_fix_differs", e3["pending_fix"])
            self.assertEqual(e3["expected_route"], "skin")
            # creature: Route B, no skin.
            e5 = [e for e in entries if e["idx"] == 5][0]
            self.assertEqual(e5["expected_route"], "body")
            self.assertIn("Creature", e5["expected_look"])
            self.assertEqual(summary["checklist_total"], len(entries))

    def test_anakin_forced_into_sample(self):
        with tempfile.TemporaryDirectory() as td:
            rp = os.path.join(td, "characters.json")
            heroes = [_hero(1, "ANAKIN SKYWALKER", skin="s",
                             body="body_c_x", score="50"),
                      _hero(2, "ZOMBIE A", skin="s",
                            body="c_sat_zmb_a", score="44"),
                      _hero(3, "ZOMBIE B", skin="s",
                            body="c_sat_zmb_b", score="45")]
            _write_roster(rp, heroes)
            loaded = csc.load_characters_json(rp)
            entries, _ = csc.build_checklist(
                loaded, {}, reskin={}, bodies_fix={},
                zombie_sample=1, controls=0)
            sample = [e for e in entries if e["priority"] == "zombie_sample"]
            self.assertEqual([e["idx"] for e in sample], [1])
            self.assertIn("FORCED INTO THE SAMPLE", sample[0]["expected_look"])

    def test_determinism(self):
        with tempfile.TemporaryDirectory() as td:
            rp = os.path.join(td, "characters.json")
            _write_roster(rp, _fixture_heroes())
            heroes = csc.load_characters_json(rp)
            e1, s1 = csc.build_checklist(heroes, {}, reskin={3: "sat_new_skin"})
            e2, s2 = csc.build_checklist(heroes, {}, reskin={3: "sat_new_skin"})
            self.assertEqual(json.dumps(e1, sort_keys=True),
                             json.dumps(e2, sort_keys=True))
            self.assertEqual(s1, s2)


class TestReviews(unittest.TestCase):
    def test_parse_skins_review(self):
        p = os.path.join(FIX, "skins_review.md")
        out = csc.parse_skins_review(p)
        self.assertEqual(out, {164: "sat_rus_pl_magenta_wasteland_skin",
                               165: "sat_usa_pl_red_proto_skin"})

    def test_parse_bodies_review(self):
        p = os.path.join(FIX, "bodies_review.md")
        out = csc.parse_bodies_review(p)
        self.assertEqual(out, {210: "body_opforce_juggernaut_neutral",
                               211: "body_sp_opforce_aq_jugg_basebody"})

    def test_parse_missing_review_is_empty(self):
        self.assertEqual(csc.parse_skins_review("/no/such/file.md"), {})
        self.assertEqual(csc.parse_bodies_review("/no/such/file.md"), {})


class TestRecord(unittest.TestCase):
    def _entries(self):
        heroes = _fixture_heroes()
        # build through the public path on a temp roster
        with tempfile.TemporaryDirectory() as td:
            rp = os.path.join(td, "characters.json")
            _write_roster(rp, heroes)
            loaded = csc.load_characters_json(rp)
            entries, _ = csc.build_checklist(
                loaded, {}, reskin={3: "sat_new_skin"},
                zombie_sample=2, controls=1)
            return entries

    def test_summary_math(self):
        entries = self._entries()
        results = [
            {"idx": 1, "result": "right", "path_observed": "skin",
             "notes": "", "screenshot_file": "a.png"},
            {"idx": 8, "result": "wrong", "path_observed": "body",
             "notes": "rotting", "screenshot_file": "b.png"},
            {"idx": 2, "result": "no_spawn", "path_observed": "",
             "notes": "could not pick", "screenshot_file": ""},
            {"idx": 3, "result": "not_tested", "path_observed": "",
             "notes": "", "screenshot_file": ""},
            {"idx": 999, "result": "wrong", "path_observed": "skin",
             "notes": "not on list", "screenshot_file": ""},
        ]
        s = csc.summarise_results(entries, results)
        self.assertEqual(s["tested"], 4)  # 999 counts as tested (unknown idx)
        self.assertEqual(s["right"], 1)
        self.assertEqual(s["wrong"], 2)  # idx 8 + unknown 999
        self.assertEqual(s["no_spawn"], 1)
        # not_tested counts checklist heroes only: 3 on-list heroes were
        # tested (idx 1, 8, 2), so 7 - 3 = 4, not 7 - 4.
        self.assertEqual(s["not_tested"], len(entries) - 3)
        # pass rate is on-list only: 1 right of 3 on-list tested.
        self.assertAlmostEqual(s["pass_rate_tested"], 1 / 3)
        self.assertEqual(s["unknown_idx"], [999])
        self.assertEqual(len(s["failed_heroes"]), 1)  # only idx 8 is on list
        self.assertEqual(s["failed_heroes"][0]["idx"], 8)
        self.assertEqual(s["wrong_by_route"], {"skin": 1, "unknown": 1})

    def test_empty_results(self):
        entries = self._entries()
        s = csc.summarise_results(entries, [])
        self.assertEqual(s["tested"], 0)
        self.assertIsNone(s["pass_rate_tested"])

    def test_parse_results_csv_and_json(self):
        with tempfile.TemporaryDirectory() as td:
            cp = os.path.join(td, "r.csv")
            with open(cp, "w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["check_no", "idx", "name", "result",
                            "path_observed", "notes", "screenshot_file"])
                w.writerow([1, 1, "X", "RIGHT", "SKIN", "", ""])
                w.writerow([2, 2, "Y", "bogus", "", "", ""])
            rows = csc.parse_results(cp)
            self.assertEqual(rows[0]["result"], "right")
            self.assertEqual(rows[0]["path_observed"], "skin")
            self.assertEqual(rows[1]["result"], "not_tested")  # bad value
            jp = os.path.join(td, "r.json")
            with open(jp, "w") as fh:
                json.dump([{"idx": 5, "result": "wrong",
                            "path_observed": "body"}], fh)
            self.assertEqual(csc.parse_results(jp)[0]["idx"], 5)


class TestCLI(unittest.TestCase):
    def test_generate_and_record_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            rp = os.path.join(td, "characters.json")
            _write_roster(rp, _fixture_heroes())
            out = os.path.join(td, "out")
            r = subprocess.run(
                [sys.executable, os.path.join(ROOT, "character_spawn_check.py"),
                 "generate", rp, "--out-dir", out],
                capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            for f in ("checklist.json", "checklist.csv", "checklist.md",
                      "results_template.csv", "HOW_TO_RUN.md"):
                self.assertTrue(os.path.exists(os.path.join(out, f)), f)
            # record: mark the first two entries right/wrong
            data = json.load(open(os.path.join(out, "checklist.json")))
            res = os.path.join(td, "results.csv")
            with open(res, "w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["check_no", "idx", "name", "result",
                            "path_observed", "notes", "screenshot_file"])
                w.writerow([1, data["entries"][0]["idx"],
                            data["entries"][0]["name"], "right", "skin",
                            "", "a.png"])
                w.writerow([2, data["entries"][1]["idx"],
                            data["entries"][1]["name"], "wrong", "body",
                            "headless", "b.png"])
            r = subprocess.run(
                [sys.executable, os.path.join(ROOT, "character_spawn_check.py"),
                 "record", os.path.join(out, "checklist.json"), res,
                 "--out", os.path.join(td, "summary.md")],
                capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Tested: 2 (right 1, wrong 1", r.stdout)
            self.assertIn("Pass rate (of tested): 50.0%", r.stdout)

    def test_generate_missing_file_exits_2(self):
        r = subprocess.run(
            [sys.executable, os.path.join(ROOT, "character_spawn_check.py"),
             "generate", "/no/such/roster.json"],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


@unittest.skipUnless(os.environ.get("BW_SPAWN_ROSTER"),
                     "no repo data dir (set BW_SPAWN_ROSTER)")
class TestRealRoster(unittest.TestCase):
    """Real-data checks. Skipped without BW_SPAWN_ROSTER."""

    def setUp(self):
        d = os.environ["BW_SPAWN_ROSTER"]
        self.roster = os.path.join(d, "characters.json")
        self.hb = os.path.join(d, "hero_bodies.json")
        self.skins = os.path.join(d, "character_skins_fix_review.md")
        self.bodies = os.path.join(d, "character_bodies_fix_review.md")

    def test_real_counts(self):
        heroes = csc.load_characters_json(self.roster)
        self.assertEqual(len(heroes), 738)
        hb = csc.load_hero_bodies_json(self.hb)
        reskin = csc.parse_skins_review(self.skins)
        self.assertEqual(len(reskin), 17)
        bodies_fix = csc.parse_bodies_review(self.bodies)
        self.assertEqual(len(bodies_fix), 252)
        entries, summary = csc.build_checklist(
            heroes, hb, reskin={i: s for i, s in reskin.items()},
            bodies_fix=bodies_fix)
        self.assertEqual(summary["by_priority"]["below_50"], 10)
        self.assertEqual(summary["by_priority"]["headless"], 6)
        self.assertEqual(summary["by_priority"]["reskinned"], 17)
        self.assertEqual(summary["by_priority"]["creature"], 3)
        self.assertEqual(summary["by_priority"]["control"], 6)
        self.assertEqual(summary["checklist_total"], 62)
        self.assertTrue(any("ANAKIN" in e["name"] for e in entries))
        self.assertTrue(all(e["idx"] != 0 for e in entries))
        # every below-50 hero is check #1..10 in score order
        below = [e for e in entries if e["priority"] == "below_50"]
        self.assertEqual([e["idx"] for e in below],
                         [347, 678, 729, 210, 211, 212, 349, 360, 647, 639])
        headless = [e for e in entries if e["priority"] == "headless"]
        self.assertEqual([e["idx"] for e in headless],
                         [106, 143, 237, 238, 338, 601])


if __name__ == "__main__":
    unittest.main(verbosity=1)
