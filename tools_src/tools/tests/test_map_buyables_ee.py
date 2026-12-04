"""Tests for tools/map_buyables.py and tools/map_ee_steps.py (Map Maker buyables + Easter egg steps).

    py -3.12 -m unittest tools/tests/test_map_buyables_ee.py -v      (from blackwing_bo7_prototype)

Reads the real projects (imp_harvest_lf_v2, imp_mustafar_m_lf_v2) and data\\ee\\zm_sat_firefly.json; writes only into
a temp folder. The game, the mods and the project files are never touched.
"""
import copy
import hashlib
import json
import os
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROTO = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
import map_buyables as MB  # noqa: E402
import map_ee_steps as ES  # noqa: E402

HARVEST = os.path.join(PROTO, "data", "maps", "imp_harvest_lf_v2.json")
MUSTAFAR = os.path.join(PROTO, "data", "maps", "imp_mustafar_m_lf_v2.json")
EE_FIREFLY = os.path.join(PROTO, "data", "ee", "zm_sat_firefly.json")


def _md5(p):
    with open(p, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


def codes(issues, level=None):
    return [i["code"] for i in issues if level is None or i["level"] == level]


class Buyables(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = MB.load_project(HARVEST)
        cls.m = MB.load_project(MUSTAFAR)

    def test_items_cover_both_lists(self):
        its = MB.items(self.h)
        self.assertEqual(len(its), len(self.h["buys"]) + len(self.h["perks"]))
        self.assertEqual({i["key"] for i in its}, {"wallbuy", "box", "perk"})
        self.assertEqual(len(MB.icons()), len(MB.KINDS))

    def test_harvest_findings(self):
        iss = MB.validate(self.h)
        self.assertIn("need_pap", codes(iss, "error"))          # Harvest import has no Pack-a-Punch
        self.assertNotIn("perk_name", codes(iss, "error"))      # 12-01 fixed: village perk names now resolve via the build's perk lookup
        self.assertNotIn("in_wall", codes(iss, "error"))        # the box's own clip is not a wall
        self.assertNotIn("unreachable", codes(iss, "error"))
        self.assertIn("perks_missing", codes(iss, "warn"))

    def test_mustafar_clean(self):
        iss = MB.validate(self.m)
        self.assertEqual(codes(iss, "error"), [], [i["text"] for i in iss if i["level"] == "error"])
        self.assertIn("need_armor", codes(iss, "warn"))

    def test_checks_trip(self):
        p = copy.deepcopy(self.m)
        b = next(x for x in p["buys"] if x["kind"] == "mystery box")
        b2 = dict(b, id="boxdup", pos=[b["pos"][0] + 10, b["pos"][1], b["pos"][2]])
        p["buys"].append(b2)
        p["buys"].append(dict(b, id="far", pos=[999999.0, 999999.0, 0.0]))
        p["buys"].append(dict(b, id="cheap", kind="pap", price=5, pos=[b["pos"][0] + 400, b["pos"][1], b["pos"][2]]))
        wb = next(x for x in p["buys"] if x["kind"] == "wall-buy")
        p["buys"].append(dict(wb, id="nogun", what=""))
        iss = MB.validate(p, perks="map")
        e = codes(iss, "error")
        for c in ("overlap", "outside", "price", "no_weapon"):
            self.assertIn(c, e)
        self.assertNotIn("perks_missing", codes(iss))

    def test_unreachable(self):
        p = copy.deepcopy(self.h)
        reach = MB.room_doors(p)
        reach.pop("barn")
        p["buys"].append(MB.make_record(p, "pap", [3712.0, 0.0, 0.0]))
        self.assertIn("unreachable", codes(MB.validate(p, reach=reach), "error"))

    def test_shop_index(self):
        idx, how = MB.shop_index({"perk": "bacta_surge", "name": "Bacta Surge"})
        self.assertEqual(how, "name")
        self.assertEqual(MB.shop_index({"perk": "bacta_surge", "name": "Healer's Brew"})[1], "id")

    def test_add_move_remove_snap(self):
        p = copy.deepcopy(self.h)
        n = len(p["buys"])
        r = MB.add_item(p, "wunderfizz", [-500.0, 0.0, 0.0])
        self.assertEqual(r["kind"], "wunderfizz")
        self.assertEqual(r["room"], "square")
        MB.move_item(p, r["id"], [3700.0, 0.0, 0.0], 90)
        self.assertEqual(r["room"], "barn")
        self.assertTrue(MB.remove_item(p, r["id"]))
        self.assertEqual(len(p["buys"]), n)
        x, y, z, yaw = MB.snap_to_wall(p, 4200.0, 10.0)
        self.assertAlmostEqual(x, 4222.5)
        self.assertEqual(yaw, 90.0)
        pk = MB.add_item(p, "perk", [-500.0, 0.0, 0.0], perk="Juggernog")
        self.assertTrue(pk["id"].startswith("perk"))

    def test_auto_place_dry_run(self):
        before = _md5(HARVEST)
        res = MB.auto_place(HARVEST, dry_run=True, perk_limit=4)
        self.assertIsNone(res["written"])
        self.assertEqual(_md5(HARVEST), before)
        keys = [p["key"] for p in res["proposals"]]
        for k in ("pap", "armor", "wunderfizz", "crafting"):
            self.assertIn(k, keys)
        self.assertEqual(keys.count("perk"), 4)
        self.assertNotIn("need_pap", codes(res["issues"]))
        err = [i for i in res["issues"] if i["level"] == "error" and i["id"] in {p["id"] for p in res["proposals"]}
               and i["code"] != "perk_name"]
        self.assertEqual(err, [], err)
        need = MB.room_doors(res["project"])
        pap = next(p for p in res["proposals"] if p["key"] == "pap")
        self.assertEqual(pap["room"], "barn")                  # deepest (most door Essence) area
        self.assertTrue(all(MB.room_at(res["project"], p["pos"][0], p["pos"][1]) in need for p in res["proposals"]))

    def test_auto_place_mustafar_reachable(self):
        res = MB.auto_place(self.m, kinds=["box", "wallbuy", "armor"], dry_run=True)
        self.assertTrue(res["proposals"])
        self.assertNotIn("unreachable", codes(res["issues"], "error"))
        self.assertEqual(len(self.m["buys"]), 12)               # dict input is copied, not changed

    def test_write_copy_only(self):
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "copy.json")
            res = MB.auto_place(self.m, kinds=["armor"], dry_run=False, out=out)
            self.assertEqual(res["written"], os.path.abspath(out))
            with open(out, encoding="utf-8") as fh:
                self.assertEqual(len(json.load(fh)["buys"]), 13)
        with self.assertRaises(ValueError):
            MB.save_copy(self.m, MUSTAFAR)
        with self.assertRaises(ValueError):
            MB.auto_place(self.m, dry_run=False)               # dict input needs out=


class EESteps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = MB.load_project(HARVEST)
        cls.m = MB.load_project(MUSTAFAR)

    def chain(self, proj, pts):
        st = []
        for p in pts:
            ES.add_step(st, proj, p)
        return st

    def test_chain_valid(self):
        st = self.chain(self.h, [[-500.0, 0.0, 16.0], [3700.0, 0.0, 16.0], [-1600.0, 0.0, 16.0]])
        self.assertEqual(st[1]["requires"], ["s01"])
        iss = ES.validate(self.h, st)
        self.assertEqual(codes(iss, "error"), [])
        self.assertIn("doors", codes(iss, "info"))

    def test_cycle_missing_outside(self):
        st = self.chain(self.h, [[-500.0, 0.0, 16.0], [3700.0, 0.0, 16.0]])
        st[0]["requires"] = ["s02"]
        st.append(dict(ES.new_step(self.h, [999999.0, 0.0, 0.0], steps=st), requires=["nope"], trigger="dance"))
        e = codes(ES.validate(self.h, st), "error")
        for c in ("cycle", "missing_dep", "outside", "trigger"):
            self.assertIn(c, e)

    def test_order_topological(self):
        st = self.chain(self.h, [[-500.0, 0.0, 16.0]] * 3)
        st[0]["requires"] = ["s03"]
        st[2]["requires"] = []
        ids, cyc = ES.order(st)
        self.assertEqual(cyc, [])
        self.assertEqual(ids, ["s03", "s01", "s02"])
        pos = {s: i for i, s in enumerate(ids)}
        for s in st:
            for r in s["requires"]:
                self.assertLess(pos[r], pos[s["id"]])

    def test_remove_relinks(self):
        st = self.chain(self.h, [[-500.0, 0.0, 16.0]] * 3)
        ES.remove_step(st, "s02")
        self.assertEqual(st[1]["requires"], ["s01"])

    def test_round_trip_harvest_ee(self):
        with open(EE_FIREFLY, encoding="utf-8-sig") as fh:
            ee = json.load(fh)
        st = ES.from_ee_maker(ee, self.h)
        self.assertEqual(len(st), len(ee["steps"]))
        iss = ES.validate(self.h, st)
        self.assertEqual(codes(iss, "error"), [], [i["text"] for i in iss if i["level"] == "error"])
        out, probs = ES.to_ee_maker(self.h, st, boss=ee.get("boss"))
        self.assertEqual([s["pos"] for s in out["steps"]], [s["pos"] for s in ee["steps"]])
        self.assertEqual(out["map"], self.h["bo7map"])
        self.assertEqual(out["frame"]["anchor"], self.h["anchor_bo7"])
        self.assertEqual([p for p in probs if p[0] == "error"], [])

    def test_export_guards(self):
        st = self.chain(self.m, [[-944.0, -3504.0, 126.0]])
        with tempfile.TemporaryDirectory() as td:
            p, _ = ES.export(self.m, st, os.path.join(td, "ee.json"))
            with open(p, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["steps"][0]["pos"], [0.0, 0.0, 8.0])
            with self.assertRaises(ValueError):
                ES.export(self.m, st, p)                        # exists
        with self.assertRaises(ValueError):
            ES.export(self.m, st, os.path.join(ES.EE_LIVE_DIR, "zm_sat_firefly.json"))


if __name__ == "__main__":
    unittest.main()
