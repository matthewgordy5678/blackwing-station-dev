"""test_playtest_core.py - tools/playtest_core.py with lines copied from real logs (12-01). No game, no real files."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import playtest_core as PC  # noqa: E402

MUS = next(c for c in PC.checklists() if c["id"] == "mustafar")
ANY = next(c for c in PC.checklists() if c["id"] == "any")
G = "k1 mod: blackwing status: geo_imp_startroom_dbg = "
HEAD = ("---- pid 6556\ngsc: linker finalize 0 (server 0) entries=106 frontend=1\n"
        "lua: K4 save context slot=zm_sat_mantis gt=zm_rb load=0:1\n"
        "gsc: linker finalize 0 (server 0) entries=2156 frontend=0\n")
BODY = ("gsc: link bw_core.gsc -> 0\ngsc: caltherisbossrush.gscc not linked (unresolved imports)\n"
        "save init ok=1 slot=zm_sat_mantis load=0:1\n"
        "k1 mod: blackwing status: bw_startroom_st = on imp_mustafar_start_zm_sat_mantis (map row bwsr=mustafar, gametype 'zm_rb' on zm_sat_mantis)\n"
        "k1 mod: blackwing parity: gsc modes: round 1\n"
        + G + "geo imp_startroom room.r10: spawned 37 of 37 tiles, 0 without a brush class; live tiles 65, map entities 516\n"
        + G + "zspawn 1: room spawn 20 (1349 from the nearest player, quality 1 of 3), 0 left alone\n")
OFF = "k1 mod: blackwing testmode: gsc: loaded: switch file off, dvar bw_testmode ''\n"
ON = "k1 mod: blackwing testmode: in match: test mode ON (bw_tm_active 1)\n"
BACK = G + "geo imp_startroom start_move_0: player 0 -> spawn 0 at 1 2 3 (navmesh, yaw 180; put back by the host (jumped 1421 in 96 ms, 1421 from the spawn), 10 s into the life)\n"
STAY = G + "geo imp_startroom start_ok_0: player stayed on the map 30 s\n"
LOOK = "k1 mod: blackwing status: geo_look_x_st = look mustafar_start_zm_sat_mantis: rooms shown 14 (units 14 of 14), props live %d of cap 110, failed spawns 0, made 70\n"


def st(text, cl=MUS):
    return {c["id"]: c["status"] for c in PC.evaluate(text, cl)[1]}


class T(unittest.TestCase):
    def test_no_match(self):
        self.assertEqual(st("---- pid 1\ngsc: linker finalize 0 (server 0) entries=1 frontend=1\n"), {"match": PC.NOSEE})
        self.assertEqual(st(""), {"match": PC.NOSEE})

    def test_good_match(self):
        s = st(HEAD + BODY + OFF + STAY + LOOK % 70 + "gsc modes: round 5\n")
        self.assertEqual(set(s.values()), {PC.PASS}, s)

    def test_silence_is_never_a_pass(self):
        s = st(HEAD + "save init ok=1 slot=zm_sat_mantis load=0:1\n")
        self.assertEqual({k for k, v in s.items() if v == PC.PASS}, {"match", "map"})

    def test_wrong_map_stops(self):
        s = st((HEAD + BODY).replace("zm_sat_mantis", "zm_locust"))
        self.assertEqual(s["map"], PC.FAIL)
        self.assertNotIn("rooms", s)

    def test_old_session_is_ignored(self):
        self.assertEqual(st(HEAD + BODY + "---- pid 7\n"), {"match": PC.NOSEE})

    def test_back_in_lobby_keeps_the_match_only(self):
        m = PC.last_match(HEAD + BODY + "gsc: linker finalize 0 (server 0) entries=106 frontend=1\ngsc: link bw_x.gsc -> -1\n")
        self.assertTrue(m["ended"])
        self.assertNotIn("bw_x", m["text"])

    def test_problems(self):
        s = st(HEAD + BODY.replace("37 of 37", "30 of 37") + ON + BACK + STAY + LOOK % 0 + "gsc: link bw_x.gsc -> -1\n")
        self.assertEqual([s[k] for k in ("rooms", "testmode", "stay", "look", "scripts", "rounds")],
                         [PC.FAIL, PC.WARN, PC.WARN, PC.FAIL, PC.FAIL, PC.NOSEE])

    def test_glued_lines(self):
        self.assertEqual(st((HEAD + BODY).replace("\nsave init", "save init"))["match"], PC.PASS)

    def test_general_map(self):
        s = st((HEAD + BODY + OFF).replace("zm_sat_mantis", "zm_locust"), ANY)
        self.assertEqual(s["scripts"], PC.PASS)
        self.assertNotIn("rooms", s)

    def test_verdict_and_save(self):
        yes = {q["id"]: {"answer": "yes"} for q in MUS["questions"]}
        m, good = PC.evaluate(HEAD + BODY + OFF + STAY + LOOK % 70 + "gsc modes: round 5\n", MUS)
        v = lambda c, a: PC.make_result(MUS, c, a, "x.log", m)["verdict"]  # noqa: E731
        self.assertEqual(v(good, yes), "WORKS")
        self.assertTrue(v(good, {}).startswith("NOT FINISHED"))
        self.assertEqual(v(good, dict(yes, box={"answer": "no"})), "PROBLEMS: 1")
        _m, tm = PC.evaluate(HEAD + BODY + ON + STAY + LOOK % 70 + "gsc modes: round 5\n", MUS)
        self.assertTrue(v(tm, yes).startswith("NOT A REAL TEST"))
        with tempfile.TemporaryDirectory() as d:
            r = PC.make_result(MUS, good, yes, "x.log", m)
            self.assertNotEqual(PC.save_result(r, d), PC.save_result(r, d))
            self.assertEqual(len(PC.history(d)), 2)
            self.assertIn("WORKS", PC.report(r, MUS))


if __name__ == "__main__":
    unittest.main()
