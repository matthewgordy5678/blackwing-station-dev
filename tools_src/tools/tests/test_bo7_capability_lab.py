"""test_bo7_capability_lab.py - the list, the switch and reading the answers, all on pretend folders."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bo7_capability_lab as L  # noqa: E402
import test_everything_core as TE  # noqa: E402

GOOD = {"step_1": "stock 1 nonsense 0", "step_2": "bo3 antenna 0", "step_3": "placed 3 of 3", "step_4": "camos 2", "step_5": "gun with camo camo_b placed",
        "step_6": "path point moved 64 units", "step_7": "START mp_infil_zm_sat_firefly_igc_tr", "camo_1": "camo_a", "camo_2": "camo_b"}


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.old = L.MATRIX, L.DOC, L.STORE, L.OUT, L.T.PACKS, L.T.MODS, L.C.NAMES, L.C.MADE, L.C.LIVE, L.P.KRONOS
        real = L.load()
        L.MATRIX, L.DOC, L.STORE, L.OUT = (os.path.join(self.t, x) for x in ("m.json", "d.md", "lab/settings.json", "out/results.json"))
        L.T.PACKS, L.T.MODS, L.C.NAMES, L.C.MADE, L.C.LIVE = (os.path.join(self.t, x) for x in ("packs", "k/mods", "names.json", "camos", "live"))
        L.P.KRONOS = os.path.join(self.t, "k")
        os.makedirs(L.T.MODS)
        L.T.jsave(L.MATRIX, real)
        L.T.jsave(os.path.join(L.T.PACKS, L.PACK, "pack.json"), {"name": L.PACK, "rows": [{"hash": "%016x" % L.P.xhash("a"), "file": "a.png", "also_on": [],
                  "chance": "shared file", "material": "m"}], "notes": [], "memory_mb": 1})
        os.makedirs(os.path.join(L.T.PACKS, L.PACK, "images"))

    def tearDown(self):
        L.MATRIX, L.DOC, L.STORE, L.OUT, L.T.PACKS, L.T.MODS, L.C.NAMES, L.C.MADE, L.C.LIVE, L.P.KRONOS = self.old
        shutil.rmtree(self.t)

    def test_real_list(self):
        d = L.load()
        self.assertEqual(len({r["id"] for r in d["rows"]}), len(d["rows"]))
        for r in d["rows"]:                                     # live needs tested, blocked is never live before the game said so
            self.assertTrue(r["tested"] or not r["live"], r["id"])
            self.assertTrue(r["needs"] or r["state"] in ("supported", "stock only"), r["id"])
        self.assertEqual({f["folder"] for f in d["folders"] if f["read"]}, {"Images", "Camos", "Audio", "Lua"})

    def test_switch(self):
        with self.assertRaises(RuntimeError):
            L.on(running=True)
        self.assertNotIn("risky", L.on(running=False))
        self.assertEqual(L.T.jload(L.STORE, {})["values"], {"run": 1})
        self.assertTrue(os.path.isdir(os.path.join(L.T.MODS, "bw_tex_" + L.PACK)))
        L.off(running=False)
        self.assertFalse(os.path.isfile(L.STORE) or os.listdir(L.T.MODS))
        L.T.jsave(L.C.NAMES, {"camo_a": 1, "camo_b": 2})
        self.assertIn("camo_b", L.on(True, running=False))
        self.assertEqual(L.T.jload(L.STORE, {})["values"], {"run": 1, "risky": 1})
        self.assertEqual(L.C.installed(L.C.LIVE), ["slot_test"])
        L.off(running=False)
        self.assertEqual(os.listdir(L.C.LIVE), [])

    def test_answers(self):
        v = L.verdicts(GOOD)
        self.assertEqual({k: x[0] for k, x in v.items()}, {"model_bo3": "blocked", "camo_names": "stock only", "camo_world": "untested",
                                                           "nav_block": "supported", "zone_load": "failed"})
        self.assertNotIn("model_bo3", L.verdicts(dict(GOOD, step_1="stock 0 nonsense 0")))      # a broken check proves nothing
        z = L.verdicts({"step_8": "loaded 1 after 3 half seconds, model before 0 after 1"})
        self.assertEqual(z["zone_model"][0], "stock only")
        self.assertEqual(L.verdicts({"step_8": "loaded 1 after 3 half seconds, model before 0 after 0"})["zone_model"][0], "failed")
        self.assertEqual(L.verdicts({}), {})

    def test_learn(self):
        with self.assertRaises(RuntimeError):
            L.learn()
        L.T.jsave(L.OUT, {"values": GOOD})
        said = L.learn()
        self.assertTrue(any("stopped before the end" in s for s in said))
        self.assertEqual(L.T.jload(L.C.NAMES, {}), {"camo_a": 1, "camo_b": 2})
        r = {x["id"]: x for x in L.load()["rows"]}
        self.assertTrue(r["nav_block"]["live"] and "64 units" in r["nav_block"]["game_said"])
        with open(L.DOC, encoding="utf-8") as fh:
            self.assertIn("64 units", fh.read())

    def test_suite_verdict(self):
        ok = "x blackwing status: bw_cl_1 = stock 1 nonsense 0\nx blackwing status: bw_cl_st = DONE\n"
        self.assertEqual(TE.caplab_verdict(ok)[0], TE.YELLOW)
        self.assertEqual(TE.caplab_verdict(ok.replace("DONE", "7 START x"))[0], TE.RED)
        self.assertEqual(TE.caplab_verdict("")[0], TE.RED)


if __name__ == "__main__":
    unittest.main()
