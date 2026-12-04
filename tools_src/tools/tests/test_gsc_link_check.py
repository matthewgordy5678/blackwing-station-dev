"""test_gsc_link_check.py - the checker learns from the real game log, the tester reads what BO7 refused. Offline, temp files only."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gsc_port_core as G  # noqa: E402
import test_everything_core as T  # noqa: E402

LOG = """gsc: link zm_bwb_makers.gsc -> 0
gsc: zm_bwb_core.gsc unknown builtin c47d01164dd3b052
gsc: zm_bwb_core.gsc unresolved import 541e9410b85d8d5a (ns 56fb43fc0b6ee43e)
gsc: zm_bwb_core.gsc unknown builtin c47d01164dd3b052
gsc: zm_bwb_core.gsc not linked (unresolved imports)
gsc: zm_rex.gsc include 6c1f17f235760ccc missing
gsc: zm_rex.gsc not linked (unresolved imports)
"""


class LinkCheck(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.d.name, "poi_reg.log")
        with open(self.log, "w", encoding="utf-8") as fh:
            fh.write(LOG)

    def tearDown(self):
        self.d.cleanup()

    def test_read_log(self):
        r = G.read_game_log(self.log)
        self.assertEqual((r["zm_bwb_makers"]["ok"], r["zm_bwb_makers"]["refused"]), (1, 0))
        self.assertEqual(r["zm_bwb_core"]["refused"], 1)
        self.assertEqual(len(r["zm_bwb_core"]["why"]), 2)
        self.assertIn("missing", r["zm_rex"]["why"][0])

    def test_learn_denies(self):
        out = os.path.join(self.d.name, "seen.json")
        s = G.learn(self.log, folders=[self.d.name], out=out)["seen"]
        self.assertIn("c47d01164dd3b052", s["bi_no"])
        self.assertIn("56fb43fc0b6ee43e::541e9410b85d8d5a", s["fn_no"])
        self.assertEqual(G.load_seen(out), s)

    def test_real_knowledge_is_kept(self):
        s = G.load_seen()                                       # getdvarstring must never be forgotten
        self.assertIn("c47d01164dd3b052", s["bi_no"])
        self.assertFalse(set(s["bi_no"]) & set(s["bi_ok"]))

    def test_call_forms(self):
        """12-03: findpath alone made BO7 refuse a whole script, "player findpath(..)" works"""
        f = G.call_forms("x() { a = findpath(b, c); d = self findpath(b, c); e.f[1] setorigin(g); if (h) foo(); wait 1; thread bar(); }")
        self.assertEqual((f["findpath"], f["setorigin"], f["bar"], f.get("foo")), ("fm", "m", "f", None))
        self.assertEqual((G.load_forms().get("findpath"), G.load_forms().get("magicbullet")), ("m", "f"))

    def test_untranslated_group_name(self):
        """12-03: wallbuy:: is in BO7 but the decompiler leaves its name hashed, the checker refused every call in it"""
        f = os.path.join(self.d.name, "zm_x.gsc")
        with open(f, "w", encoding="utf-8") as fh:
            fh.write("\n".join(['#using scripts\\mp\\wallbuy;', 'x(a)', '{', '    wallbuy::function_ef135a26415497af(a, "white");', '    wallbuy::function_0123456789abcdef(a);', '}']))
        r = G.check(f)
        self.assertEqual(len(r["missing"]), 1, r)
        self.assertIn("0123456789abcdef", r["missing"][0]["call"])

    def test_newstuff_verdict(self):
        ok = "blackwing status: bw_tfx_gsc = loaded\n" + "".join("blackwing status: bw_nt_st = LIGHT %s set=%s\n" % (x, x) for x in "abcdef")
        ok += "blackwing status: bw_nt_st = POWERUP before=500 after=1000\nblackwing status: bw_nt_st = THEMED dropped=nuke\n"
        self.assertEqual(T.newstuff_verdict(ok + "blackwing status: bw_nt_st = TRAP near=3 killed=4\n")[0], T.GREEN)
        self.assertEqual(T.newstuff_verdict(ok + "blackwing status: bw_nt_st = TRAP near=3 killed=0\n")[0], T.RED)
        self.assertEqual(T.newstuff_verdict("")[0], T.RED)


if __name__ == "__main__":
    unittest.main()
