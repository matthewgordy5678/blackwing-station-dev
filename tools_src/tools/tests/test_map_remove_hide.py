"""Tests for map_remove_hide.py (Map Maker Remove / Hide panel, 12-01 claude-remove-hide).

Offline, synthetic data. Run: py -3.12 tools\\tests\\test_map_remove_hide.py
"""
import os
import re
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.join(TOOLS, "startroom"))
import map_remove_hide as RH  # noqa: E402


def proj(**kw):
    p = {"map": "imp_t", "title": "T", "bo7map": "zm_sat_test", "anchor_bo3": [0.0, 0.0, 0.0],
         "anchor_bo7": [1000.0, 2000.0, 100.0], "rooms": [{"id": "r1", "bounds": {"x0": -200, "y0": -200,
                                                                                   "x1": 200, "y1": 200}}],
         "props": [{"bo7_model": "our_table"}]}
    p.update(kw)
    return p


def ent(i, model, x, y, z=100.0, cls="script_model", tn="", nw=""):
    return {"id": "e%d" % i, "classname": cls, "targetname": tn, "noteworthy": nw, "model": model,
            "origin": [x, y, z], "dist": 0}


ENTS = [ent(1, "crate_a", 1100, 2100), ent(2, "crate_b", 5000, 5000), ent(3, "sat_zm_mystery_box_fxanim", 1000, 2000),
        ent(4, "door_x", 1000, 2000, tn="zombie_door"), ent(5, "our_table", 1050, 2050), ent(6, "", 1000, 2000),
        ent(7, "bus", 1000, 2000, cls="script_brushmodel"), ent(8, "sat_zm_large_ammo_crate", 1001, 2001),
        ent(9, "crate_c", 1100, 2100, z=2000.0)]


class Settings(unittest.TestCase):
    def test_missing_is_off(self):
        self.assertEqual(RH.settings({})["mode"], "off")
        self.assertFalse(RH.is_on(proj()))

    def test_set_and_clear(self):
        p = proj()
        RH.set_settings(p, mode="near", margin=99999)
        self.assertEqual(p["remove_hide"]["margin"], RH.MARGIN_MAX)
        RH.set_settings(p, mode="off")
        self.assertNotIn("remove_hide", p)
        with self.assertRaises(ValueError):
            RH.set_settings(p, mode="nuke")

    def test_parse_dump(self):
        d = RH.parse_dump({"e1": "script_model|-|-|crate|1 2 3|50", "summary": "x", "e2": "bad"})
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]["targetname"], "")
        self.assertEqual(d[0]["origin"], [1.0, 2.0, 3.0])


class Preview(unittest.TestCase):
    def test_keep_rules(self):
        ours = {"our_table"}
        why = {e["id"]: RH.keep_reason(e, ours) for e in ENTS}
        self.assertIsNone(why["e1"])
        for k in ("e3", "e4", "e5", "e6", "e7", "e8"):
            self.assertIsNotNone(why[k], k)

    def test_modes(self):
        p = proj()
        near = RH.preview(p, ENTS, mode="near", margin=0)
        self.assertEqual((near["hide"], near["total"]), (1, 3))       # crate_a only (crate_c too high, crate_b far)
        al = RH.preview(p, ENTS, mode="all")
        self.assertEqual(al["hide"], 3)
        self.assertEqual(al["frees"], 0)                              # hide frees no entity
        pk = RH.preview(p, ENTS, mode="pick", picked=[{"host": "zm_sat_test", "model": "crate_b",
                                                       "origin": [5010, 5000, 100], "delete": True}])
        self.assertEqual((pk["hide"], pk["delete"]), (1, 0))          # delete not proven -> hide
        off = RH.preview(p, ENTS, mode="off")
        self.assertEqual(off["hide"], 0)

    def test_yaw_frame(self):
        p = proj(yaw=90, **{"import": {"startroom": {}}})
        x, y, _z = RH.to_local(p, [1000, 2300, 100])
        self.assertAlmostEqual(x, 300.0, places=3)
        self.assertAlmostEqual(y, 0.0, places=3)
        wx, wy = RH.to_world(p, x, y)
        self.assertAlmostEqual(wx, 1000.0, places=3)
        self.assertAlmostEqual(wy, 2300.0, places=3)


class Gsc(unittest.TestCase):
    def test_functions_rules(self):
        g = RH.gsc_functions("imp_t")
        self.assertNotIn("@", g.replace('@"', ""))                    # every placeholder filled
        code = re.sub(r'"[^"]*"', '""', "\n".join(l.split("//")[0] for l in g.splitlines()))
        self.assertIsNone(re.search(r"(?<![\w.])0(?![\w.])", code), "literal 0 in GSC")
        for fn in ("snap", "tick", "apply", "pick", "show", "mode", "block"):
            self.assertIn("gp_imp_t_clr_%s()" % fn if fn != "block" else "gp_imp_t_clr_block(m)", g)
        self.assertIn("notsolid()", g)

    def test_import_gate(self):
        loader = ('gp_imp_t_main()\n{\n    gp_imp_t_log("start", "waiting for level.gamemodebundle (max 20 s)");\n'
                  "    for (;;)\n    {\n        gp_imp_t_ip_gate();\n    }\n}\n")
        self.assertEqual(RH.import_gate(loader, "imp_t", proj()), loader)      # off: byte-identical
        p = proj()
        RH.set_settings(p, mode="pick", picked=[{"model": "crate_a", "origin": [1, 2, 3], "delete": True}])
        out = RH.import_gate(loader, "imp_t", p, log=lambda *_a: None)
        self.assertIn("gp_imp_t_clr_cfg();\n    gp_imp_t_clr_snap();", out)
        self.assertIn("gp_imp_t_ip_gate();\n        gp_imp_t_clr_tick();", out)
        self.assertIn('"crate_a,1,2,3,2"', out)                                # 2 = hide (delete not proven)
        self.assertIn('level.gp_imp_t_vclr = int("3");', out)
        with self.assertRaises(SystemExit):
            RH.import_gate("nothing", "imp_t", p, log=lambda *_a: None)

    def test_startroom_precedence(self):
        w = proj()
        self.assertIsNone(RH.startroom_clear(None, {}, w))
        r = RH.startroom_clear(None, {"clear_host": True, "clear_margin": 700}, w)
        self.assertEqual((r["s"]["mode"], r["s"]["margin"]), ("near", 700.0))
        src = proj()
        RH.set_settings(src, mode="all")
        self.assertEqual(RH.startroom_clear(src, {"clear_host": True}, w)["s"]["mode"], "all")
        RH.set_settings(src, mode="off", picked=[{"model": "m", "origin": [1, 2, 3]}])
        self.assertIsNone(RH.startroom_clear(src, {"clear_host": True}, w))  # panel Off wins over MAPS

    def test_startroom_uses_shared(self):
        import make_startroom as SR
        self.assertIs(SR.CLEAR_BLOCK, RH.KEEP_WORDS)

    def test_export_old(self):
        p = proj()
        RH.set_settings(p, mode="pick", picked=[{"model": "crate_a", "origin": [1, 2, 3]}])
        with tempfile.TemporaryDirectory() as d:
            for t in RH.OLD_TARGETS:
                path, text = RH.export_hide_script(p, t, os.path.join(d, t))
                self.assertTrue(os.path.isfile(path))
                self.assertIn('"crate_a"', text)
                self.assertIn("UNVERIFIED", text)
            with self.assertRaises(ValueError):
                RH.export_hide_script(p, "bo7", d)


if __name__ == "__main__":
    unittest.main(verbosity=1)
