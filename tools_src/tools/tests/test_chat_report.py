"""test_chat_report.py - the plain group chat report (tools/test_chat_report.py) with pretend runs. Never touches the real chat."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import test_chat_report as R  # noqa: E402
import test_everything_core as T  # noqa: E402

TOOLS = [({"id": "a", "name": "Blackwing Good Maker", "script": "tools/good.pyw"}, {"state": "bo7", "why": ""}),
         ({"id": "b", "name": "Bad Maker", "script": "tools/bad.pyw", "tests": "tools/tests/test_bad.py"}, {"state": "bo7", "why": ""}),
         ({"id": "c", "name": "Trap Maker", "script": "tools/good.pyw"}, {"state": "part", "why": "a trap does no damage"})]


def rep(folder, ingame=T.GREEN, bad=T.RED):
    return {"title": "t", "started": "2026-12-02T01:00:00", "folder": folder, "overnight": True, "suites": [
        {"id": "unit_tests", "group": "offline", "title": "Unit tests (x)", "items": [
            T.item("unit_tests", "test_bad", bad, "2 tests, FAILED (rc 1)", ["test_one (tests.test_bad.X)"])]},
        {"id": "tool_start", "group": "offline", "title": "Every tool window starts", "items": [
            T.item("tool_start", "good.pyw", T.GREEN, "started")]},
        {"id": "relics", "group": "ingame", "title": "Relic portal + trial", "items": [
            T.item("relics", "portal", ingame, r"see C:\Users\Somebody\x.log me@mail.com")]}]}


class Chat(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.run = os.path.join(self.d.name, "testall_1", "run_1")
        self.chat = os.path.join(self.d.name, "group_chat.md")
        with open(self.chat, "wb") as fh:
            fh.write(b"# old\r\nhello")

    def test_plain_parts(self):
        t = R.build(rep(self.run), tools=TOOLS)
        self.assertIn("NEEDS FIXING (1)", t)
        self.assertIn("1 of its tests fail: test_one", t)
        self.assertIn("WORKS IN BO7 (1)", t)
        self.assertIn("Open and pass their checks (1): Good Maker", t)
        self.assertIn("Need fixing: Bad Maker", t)
        self.assertIn("Trap Maker: a trap does no damage", t)
        self.assertIn("Perk FX sweep (215 perks) (not part of this run)", t)

    def test_nothing_personal(self):
        t = R.build(rep(self.run), tools=TOOLS)
        for w in ("Somebody", "me@mail.com"):
            self.assertNotIn(w, t)

    def test_offline_pass_is_not_called_working_in_bo7(self):
        r = rep(self.run)
        r["suites"].pop()
        t = R.build(r, tools=TOOLS)
        self.assertNotIn("WORKS IN BO7", t)
        self.assertIn("BO7 was not played", t)

    def test_fixed_and_new(self):
        t = R.build(rep(self.run, bad=T.GREEN), prev=rep(self.run), tools=TOOLS)
        self.assertIn("Fixed since the last run: test_bad", t)
        t = R.build(rep(self.run), prev=rep(self.run, bad=T.GREEN), tools=TOOLS)
        self.assertIn("New problems since the last run: test_bad", t)

    def test_added_once_and_old_text_stays(self):
        say = []
        self.assertTrue(R.post(rep(self.run), self.chat, say.append, tools=TOOLS))
        self.assertFalse(R.post(rep(self.run), self.chat, say.append, tools=TOOLS))
        with open(self.chat, "rb") as fh:
            b = fh.read()
        self.assertTrue(b.startswith(b"# old\r\nhello\r\n\r\n### overnight tester"))
        self.assertEqual(b.count(b"### overnight tester"), 1)

    def test_no_new_chat_when_the_file_is_missing(self):
        p = os.path.join(self.d.name, "nope.md")
        self.assertFalse(R.post(rep(self.run), p, lambda s: None, tools=TOOLS))
        self.assertFalse(os.path.exists(p))

    def test_tool_list_ids_exist(self):
        import json
        with open(R.TOOLS_FILE, encoding="utf-8") as fh:
            known = json.load(fh)["tools"]
        self.assertEqual(set(known) - {d["id"] for d, _k in R.load_tools()}, set())

    def test_relic_verdict(self):
        s = "k1 mod: blackwing status: bw_rt_gsc = loaded\n"
        self.assertEqual(T.relic_verdict("")[0], T.RED)
        self.assertIn("no relic portal", T.relic_verdict(s)[1])
        d = s + "k1 mod: blackwing status: bw_rt_test_st = DONE astra_1 zombies=9 paused=1 resumed=%d\n"
        self.assertEqual(T.relic_verdict(d % 1)[0], T.YELLOW)        # no steps, no green portal, no other place seen
        e = s + "\n".join(("bw_rt_test_st = STEP 0 find things=3", "bw_rt_stock = BO7's own portal is there", "trial, bo7 place 1", ""))
        self.assertEqual(T.relic_verdict(e + (d % 1)[len(s):])[0], T.GREEN)
        self.assertEqual(T.relic_verdict(d % 0)[0], T.RED)

    def test_relic_verdict_list(self):
        """12-03 the tester plays a list: one RESULT line for each trial"""
        row = ("k1 mod: blackwing status: bw_rt_test_st = RESULT %d/2 n=3 ash_%d main=%s second=noregen colour=green there=yes waves=4/4 "
               "kills=12 refused=%s strong=4 gun=%s perks=yes shops=%s relics=yes home=yes reward=yes s=48 ok=1\n")
        a, b = row % (1, 3, "heads", "4/4", "-", "yes"), row % (2, 4, "sniper", "4/4", "yes/yes", "yes")
        self.assertEqual(T.relic_verdict(a + a + b)[0], T.GREEN)
        self.assertEqual(T.relic_verdict(a)[0], T.RED)                                          # one is missing
        for bad, word in ((row % (2, 4, "far", "3/4", "-", "yes"), "wrong hit"), (row % (2, 4, "boom", "4/4", "yes/NO", "yes"), "not taken back"),
                          (row % (2, 4, "far", "4/4", "-", "NO"), "shops stayed closed"),
                          (b.replace("ok=1", "ok=0 stop=60s"), "60 s"),
                          ("bw_rt_test_st = RESULT 2/2 n=9 - ok=0 stop=noportal\n", "no portal")):
            st, words, _ev = T.relic_verdict(a + bad)
            self.assertEqual(st, T.RED, word)
            self.assertIn(word, words)
        self.assertEqual(T.relic_verdict(a + row % (2, 4, "boom", "4/4", "-", "yes"))[0], T.YELLOW)   # the gun did not come


if __name__ == "__main__":
    unittest.main()
