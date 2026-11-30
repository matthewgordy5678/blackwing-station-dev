"""Tests for the Blackwing GobbleGum Maker (tools/gum_core.py, gum_maker.pyw logic).

    py -3 -m unittest tools/tests/test_gum_maker.py -v      (from blackwing_bo7_prototype)

Reads the real files only; the compile test writes into a temp folder. The game and the mod are never touched.
"""
import copy
import os
import re
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import gum_core as C  # noqa: E402


class Quick(unittest.TestCase):
    def setUp(self):
        self.data = C.load()

    def test_data_passes(self):
        res = C.check_all(self.data)
        self.assertEqual(C.count(res, "ERROR"), 0, res)

    def test_village_and_reaper_gums_present(self):
        names = {g["name"] for g in self.data["gums"]}
        for n in ("Food Coma", "Gravy Train", "Pass the Plate", "Malevolent Presence", "Armoured Up"):
            self.assertIn(n, names)

    def test_flags(self):
        g = copy.deepcopy(self.data["gums"][0])
        bad = dict(g, description="Teleport your whole squad to the Mystery Box.")
        msgs = [m for lv, m in C.check_gum(bad) if lv == "ERROR"]
        self.assertTrue(any("teleport" in m for m in msgs) and any("team" in m for m in msgs), msgs)
        self.assertTrue(any(lv == "ERROR" for lv, _ in C.check_gum(dict(g, value=99999))))
        self.assertTrue(any(lv == "ERROR" for lv, _ in C.check_gum(dict(g, effect="points", activation="timed"))))
        self.assertTrue(any(lv == "ERROR" for lv, _ in C.check_gum(dict(g, effect="warp"))))

    def test_gsc_block(self):
        t = C.gsc_text(self.data)
        ids = re.findall(r'bw_gum_reg\("([^"]+)"', t)
        self.assertEqual(ids, [g["id"] for g in self.data["gums"] if g.get("enabled", True)])
        block = t[t.find(C.GSC_BEGIN):t.find(C.GSC_END)]
        self.assertNotRegex(block, r"[(,] 0[,)]")  # zero is int("0")

    @unittest.skipUnless(os.path.isfile(C.ACTS), "acts.exe not found")
    def test_compiles_zero_getzero(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "zm_blackwing_gums.gsc")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(C.gsc_text(self.data))
        ok, detail = C.compile_check(p, os.path.join(d, "c"))
        self.assertTrue(ok, detail)


if __name__ == "__main__":
    unittest.main()
