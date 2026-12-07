"""Character Maker roster tests (12-01): validation rows, voice coverage sums, sound budget (read only), fixes + batch
on COPIES (temp folder, like test_character_maker.py), export, contact sheet.
Run:  py -3.12 -I "C:\\BO7 Kronos\\blackwing_bo7_prototype\\tools\\tests\\test_character_roster.py"
"""
import os as _bw_os, unittest as _bw_ut
if not _bw_os.environ.get("BW_SLOW_TESTS"):  # FULL-SUITE-HANG-015 (Claude 4): >100 s real-data test
    raise _bw_ut.SkipTest("slow real-data test, set BW_SLOW_TESTS=1 to run")
import os, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import character_maker_core as C  # noqa: E402
import character_roster as R  # noqa: E402
from test_character_maker import Base  # noqa: E402


class Roster(Base):
    def setUp(self):
        super().setUp()
        self.m = self.model()
        self.ro = R.Roster(self.m)

    def test_rows_and_summary(self):
        rows = self.ro.rows()
        self.assertEqual(len(rows), len(self.m.heroes) - 1)
        s = self.ro.summary(rows)
        self.assertEqual(s["characters"], len(rows))
        self.assertEqual(sum(s["look"].values()), len(rows))
        self.assertEqual(s["locked"], 0)
        for r in rows:
            for p in r["problems"]:
                self.assertIn(p[0], R.LEVELS)
                self.assertTrue(p[3] is None or p[3] in R.FIX_LABEL, p)

    def test_voice_coverage_adds_up(self):
        for op in list(self.ro.voice.packs)[:6]:
            c = self.ro.voice_coverage(op)
            self.assertEqual(c["real"] + c["repeat"] + c["empty"], c["slots"], op)
            self.assertEqual(c["real"], len([r for r in c["rows"] if r["status"] == "real"]))
            self.assertLessEqual(c["unique"], c["files"])

    def test_pack_budget_reads_only(self):
        op = next(iter(self.ro.voice.packs), None)
        if op is None:
            self.skipTest("no voice packs on this PC")
        audio = self.ro.voice.audio
        before = sorted(os.listdir(audio)) if os.path.isdir(audio) else []
        b = self.ro.pack_budget(op)
        self.assertIn(b["verdict"], ("SAFE", "RISKY", "WILL CRASH"))
        self.assertEqual(b["new_total"], b["current_total"] + b["delta"])
        self.assertEqual(sorted(os.listdir(audio)) if os.path.isdir(audio) else [], before)

    def test_fix_and_batch_then_save(self):
        h = self.m.hero(1)
        old = h["body"]
        d = self.ro.apply_fix(h, "body_mapsafe")
        if d:
            self.assertNotEqual(h["body"], old)
            self.assertIn(R.ALL, self.ro.maps.get(h["body"], set()))
        h["row"]["cap"] = "A VERY LONG CAPTION"
        done = self.ro.batch("cap_short")
        self.assertIn(1, [x[0]["idx"] for x in done])
        self.assertLessEqual(len(h["row"]["cap"]), 13)
        self.save(self.m)
        self.assertEqual([c for c in self.model().lua_checks() if c[0] == "ERROR"], [])

    def test_export_and_sheet(self):
        rows = self.ro.rows()
        out = os.path.join(self.tmp, "out")
        cp, mp, pp = self.ro.export(out, rows=rows)
        for p in (cp, mp, pp):
            self.assertTrue(os.path.getsize(p) > 100, p)
        pages = R.contact_sheet(self.ro, os.path.join(self.tmp, "sheet"), rows=rows[:30], per_page=20)
        self.assertEqual(len(pages), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
