"""Relic portals + relic trial places of own maps (map_relic_spots.py, 12-03): data, Validate, pack script, Easter egg step.

Offline. Run: py -3.12 tools\\tests\\test_map_relic_spots.py
"""
import copy
import json
import os
import re
import sys
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import ee_core as EE  # noqa: E402
import map_ee_steps as ES  # noqa: E402
import map_import as MI  # noqa: E402
import map_maker_core as M  # noqa: E402
import map_relic_spots as RS  # noqa: E402
import relic_hunt_core as RH  # noqa: E402

PROJECT = os.path.join(TOOLS, "..", "data", "maps", "imp_gen_classic_medium_11.json")
quiet = lambda *a, **k: None  # noqa: E731


def small():
    """two rooms with a door between them + one room nothing reaches"""
    def room(i, x0, x1):
        return {"id": i, "name": i, "zone": "zone_" + i, "level": 0,
                "bounds": {"x0": x0, "x1": x1, "y0": 0, "y1": 800, "floor_z": 0.0, "ceiling_z": 200.0}}

    def wall(i, cx, cy, hx, hy, r, purpose="wall"):
        return {"id": i, "room": r, "purpose": purpose, "center": [cx, cy, 100.0], "half": [hx, hy, 100.0], "band": [0, 200], "yaw": 0}
    return {"map": "imp_relic_t", "title": "T", "bo7map": "zm_no_such_map", "anchor_bo3": [400.0, 400.0, 0.0],
            "anchor_bo7": [0.0, 0.0, 0.0], "yaw": 0, "rooms": [room("a", 0, 800), room("b", 800, 1600), room("c", 5000, 5400)],
            "walls": [wall("w1", 800, 400, 8, 400, "a"), wall("w2", 400, 792, 400, 8, "a")],
            "doors": [{"id": "d1", "opens": ["a", "b"], "price": 750, "zone_a": "", "zone_b": "",
                       "trigger": {"center": [800, 400, 0], "half": [40, 60, 60]}}],
            "buys": [], "perks": [], "zombie_spawns": [], "player_spawns": [], "props": [], "pads": []}


class Data(unittest.TestCase):
    def test_portal_goes_on_the_wall(self):
        p = small()
        o = RS.add(p, "portal", 400, 730, 2)
        self.assertEqual((o["pos"], o["yaw"], o["band"], o["after"], o["room"]), ([400, 784 - RS.WALL_OUT, 0], 270.0, 2, "", "a"))
        o = RS.add(p, "portal", 400, 400, 1)            # no wall near: where the click was
        self.assertEqual(o["pos"], [400, 400, 0])
        self.assertEqual(len({q["id"] for q in p["relic_spots"]}), 2)

    def test_arena_has_no_colour(self):
        o = RS.add(small(), "arena", 1200, 400)
        self.assertNotIn("band", o)
        self.assertEqual(RS.colour(o), RS.ARENA_COLOUR)

    def test_words(self):
        self.assertEqual([RS.parse_band(t) for t in RS.BAND_CHOICES], [1, 2, 3])
        self.assertEqual([RS.parse_after(t) for t in RS.AFTER_CHOICES], list(RS.AFTER))
        self.assertEqual({w: c for w, c, _h in RS.BANDS.values()}, RH.BAND_WORDS)
        for bad in (RS.parse_band, RS.parse_after):
            self.assertRaises(ValueError, bad, "blue")

    def test_moves_copies_and_deletes_with_its_room(self):
        p = small()
        o = RS.add(p, "portal", 400, 400, 3)
        new = M.duplicate_items(p, [("relic_spots", o["id"])], 32, 0)
        self.assertEqual(len(p["relic_spots"]), 2)
        self.assertNotEqual(new[0][1], o["id"])
        M.move_obj(p, "relic_spots", o, 10, 0)
        self.assertEqual(o["pos"][0], 410)
        M.delete_items(p, [("rooms", "a")])
        self.assertEqual(p["relic_spots"], [])
        q = small()                                      # an old project gets no new key
        M.delete_items(q, [("rooms", "c")])
        self.assertNotIn("relic_spots", q)


class Validate(unittest.TestCase):
    def texts(self, p):
        return [(r["level"], r["kind"]) for r in RS.problems(p)]

    def test_nothing_placed_nothing_said(self):
        self.assertEqual(RS.problems(small()), [])

    def test_good(self):
        p = small()
        RS.add(p, "portal", 60, 400, 1)
        RS.add(p, "arena", 1200, 400)
        self.assertEqual(self.texts(p), [])

    def test_faults(self):
        for x, y, kind, want in ((-900, 400, "portal", ("bad", "relic outside")), (5200, 400, "portal", ("bad", "relic unreachable")),
                                 (800, 100, "portal", ("bad", "relic in wall")), (800, 100, "arena", ("bad", "relic in wall")),
                                 (5200, 400, "arena", ("info", "relic"))):
            p = small()
            RS.add(p, "portal", 60, 400, 1)
            p["relic_spots"].append({"id": "x1", "kind": kind, "band": 1, "pos": [x, y, 0], "yaw": 0, "room": "", "after": ""})
            self.assertIn(want, self.texts(p), (x, kind))

    def test_trial_place_too_near(self):
        p = small()
        RS.add(p, "portal", 400, 400, 1)
        RS.add(p, "arena", 500, 400)
        self.assertIn(("warn", "relic trial"), self.texts(p))

    def test_bad_values_never_crash(self):
        p = small()
        p["relic_spots"] = [{"id": "a"}, None, {"id": "b", "kind": "portal", "pos": ["x", 1, 2]},
                            {"id": "c", "kind": "portal", "band": 9, "pos": [60, 400, 0], "room": "a"},
                            {"id": "d", "kind": "portal", "band": 1, "after": "moon", "pos": [60, 400, 0], "room": "a"}]
        self.assertEqual([r["level"] for r in RS.problems(p)], ["bad"] * 5)
        self.assertEqual(RS.pack_rows(p, quiet), [])

    def test_map_maker_validate_calls_it(self):
        p = small()
        p["relic_spots"] = [{"id": "x1", "kind": "portal", "band": 1, "pos": [-900, 0, 0], "yaw": 0, "room": "a", "after": ""}]
        self.assertIn("relic outside", {r["kind"] for r in M.validate(p, {})})


class Pack(unittest.TestCase):
    def test_rows(self):
        p = small()
        RS.add(p, "portal", 60, 400, 1)
        RS.add(p, "portal", 1500, 400, 3)["after"] = "boss"
        RS.add(p, "portal", 5200, 400, 2)                # no route: left out
        RS.add(p, "arena", 1200, 400)
        rows = [r.split(",") for r in RS.pack_rows(p, quiet)]
        self.assertEqual([r[:4] for r in rows], [["portal", "1", "-", "-"], ["portal", "3", "boss", "d1"], ["arena", "1", "-", "d1"]])
        self.assertTrue(all(len(r) == 9 for r in rows))   # under 12: gp_ip_machz must not see a floor field
        self.assertEqual(float(rows[2][8]), 352.0)        # stays inside its room

    def test_template_rules(self):
        """Kronos: no literal 0 as a value, no array literal, no !=="""
        g = re.sub(r'"[^"\n]*"|//[^\n]*', '""', RS.TICK)
        self.assertEqual(re.findall(r"(?<![\w.])0(?![\w.])", g), [])
        self.assertEqual(re.findall(r"= \[[^\]\s]", g), [])
        self.assertNotIn("!==", g)
        self.assertEqual(g.count("{"), g.count("}"))

    def test_fields_are_the_ones_the_relic_script_reads(self):
        hunt = RH.gsc_text(RH.load())
        for f in ("origin", "angles", "band", "after", "open", "rad"):
            self.assertIn("rel_o.%s = " % f, RS.TICK)
            self.assertRegex(hunt, r"level\.bw_rt_(?:ps|pst|ar)\.%s\b|\bst\.%s\b" % (f, f))
        for v in ("bw_relic_spots", "bw_relic_arena"):
            self.assertIn("level.%s = undefined;" % v, RS.TICK)
            self.assertIn("level." + v, hunt)
        self.assertIn("bw_relic_moved = 1;", hunt)
        self.assertIn("bw_relic_moved = undefined;", RS.TICK)
        self.assertIn("gpzsp_d = 1;", hunt)

    @unittest.skipUnless(os.path.isfile(PROJECT), "no generated test map here")
    def test_whole_pack(self):
        with open(PROJECT, encoding="utf-8") as fh:
            proj = json.load(fh)
        plan = MI.fit_rooms(proj)
        old, _n = MI.gen_import_gsc(copy.deepcopy(proj), plan, 0)
        proj["relic_spots"] = []
        self.assertEqual(MI.gen_import_gsc(copy.deepcopy(proj), plan, 0)[0], old)      # none placed = the same pack
        sp = proj["anchor_bo3"]
        RS.add(proj, "portal", sp[0], sp[1], 1)
        new, _n = MI.gen_import_gsc(proj, plan, 0)
        key = proj["map"]
        self.assertIn("        gp_%s_rel_tick();\n        gp_%s_ip_gate();\n" % (key, key), new)
        self.assertIn('r[r.size] = "portal,1,-,-,', new)
        self.assertNotIn("@", "".join(new[new.index("gp_%s_rel_rows()\n{" % key):].split('@"')))


class RelicScript(unittest.TestCase):
    """tools/relic_hunt_gsc.txt on an own map"""
    @classmethod
    def setUpClass(cls):
        cls.g = RH.gsc_text(RH.load()).replace("\r\n", "\n")

    def body(self, name):
        return re.search(r"(?ms)^%s\([^)]*\)\n\{\n.*?^\}" % name, self.g).group(0)

    def test_runs_on_own_maps_with_places_only(self):
        self.assertIn("(level.bw_rt_import < 1 || level.bw_rt_own >= 1)", self.body("bw_rt_loop"))
        self.assertIn("bw_relic_spots.size >= 1", self.body("bw_rt_isown"))

    def test_no_bo7_zones_there(self):
        o = self.body("bw_rt_open")
        self.assertIn("isdefined(level.bw_rt_pls) && level.bw_rt_own < 1", o)
        self.assertRegex(o, r"level\.bw_rt_own < 1\)\n    \{\n        bw_rt_wall\(\);")
        self.assertRegex(self.body("bw_rt_spot"), r"bw_rt_own < 1\)\n    \{\n        level\.bw_rt_loc = zone_spawner::select_spawn_loc")
        self.assertIn("level.bw_rt_tc = level.bw_rt_trail[level.bw_rt_i];", self.body("bw_rt_put"))

    def test_opens_only_after(self):
        g = self.body("bw_rt_gate")
        for a in RS.AFTER:
            if a:
                self.assertIn('level.bw_rt_ga == "%s"' % a, g)
        self.assertIn('utility::flag("power_on")', g)
        self.assertIn('getdvar("bw_ee_state", "") != "done"', g)

    def test_a_won_trial_is_told(self):
        e = self.body("bw_rt_end")
        won = e[e.index("if (!level.bw_rt_ok)"):]
        self.assertIn("level.bw_relic_wins = level.bw_relic_wins + 1;", won)
        self.assertIn('level notify("bw_relic_won");', won)


class EasterEgg(unittest.TestCase):
    def step(self, **kw):
        d = EE.new_ee("zm_relic_t")
        d["steps"] = [dict(EE.new_step(1), trigger="relic", count=2, **kw)]
        return d

    def test_trigger_is_known(self):
        self.assertIn("relic", EE.TRIGGERS)
        self.assertIn("relic", ES.TRIGGERS)
        self.assertIn("relic", ES.NO_SPOT)
        self.assertEqual(set(ES.ICONS), set(EE.TRIGGERS))

    def test_the_game_gets_a_step_the_relic_script_ends(self):
        f = EE.rows_of(self.step(seconds=0))["s1"].split("|")
        self.assertEqual((f[3], f[6], f[7], f[14]), ("auto", "2", str(EE.RELIC_SECS), "relic"))
        g = RH.gsc_text(RH.load())
        self.assertIn('level.bwe_s.song != "relic"', g)
        self.assertIn("level.bwe_done = 1;", g)

    def test_count(self):
        d = self.step()
        self.assertFalse([p for p in EE.problems(d) if p[0] == "error"])
        d["steps"][0]["count"] = 0
        self.assertTrue([p for p in EE.problems(d) if p[0] == "error"])


if __name__ == "__main__":
    unittest.main()
