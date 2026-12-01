"""Tests for tools/map_doors_auto.py and tools/map_coop_check.py (Map Maker doors + co-op check).

    py -3.12 -m unittest tools/tests/test_map_doors_coop.py -v      (from blackwing_bo7_prototype)

Reads the real projects (imp_harvest_lf_v2, imp_mustafar_m_lf_v2, imp_kino_lf_v2, imp_origins_lf_v2); writes only into
a temp folder. The game and the project files are never touched (md5 checked).
"""
import copy
import hashlib
import math
import os
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROTO = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
import map_coop_check as CC  # noqa: E402
import map_doors_auto as DA  # noqa: E402
import map_maker_core as M  # noqa: E402

MAPS = os.path.join(PROTO, "data", "maps")
KEYS = ["imp_harvest_lf_v2", "imp_mustafar_m_lf_v2", "imp_kino_lf_v2", "imp_origins_lf_v2"]
PATH = {k: os.path.join(MAPS, k + ".json") for k in KEYS}
quiet = lambda *a, **k: None  # noqa: E731


def _md5(p):
    with open(p, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


class Doors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.md5 = {k: _md5(p) for k, p in PATH.items()}
        cls.res = {k: DA.propose(PATH[k], log=quiet) for k in KEYS}

    @classmethod
    def tearDownClass(cls):
        for k, p in PATH.items():
            assert _md5(p) == cls.md5[k], "source project changed: " + k

    def test_depth_prices(self):
        self.assertEqual([DA.depth_price(d) for d in (1, 2, 3, 4, 9)], [750, 1000, 1250, 1500, 1500])
        self.assertEqual([DA.depth_price(d, True) for d in (1, 2, 5)], [1000, 1250, 1250])

    def test_dry_run_writes_nothing(self):
        for k in KEYS:
            self.assertIsNone(self.res[k]["written"])

    def test_harvest_owner_prices_kept(self):
        r = self.res["imp_harvest_lf_v2"]
        self.assertEqual(r["repriced"], [])
        self.assertEqual(r["added"], [])
        self.assertEqual(r["reach_after"]["unreachable"], 0)

    def test_harvest_reprice(self):
        r = DA.propose(PATH["imp_harvest_lf_v2"], log=quiet, reprice=True)
        for d in r["project"]["doors"]:
            self.assertIn(d["price"], DA.DEPTH_PRICES + DA.DEBRIS_PRICES)
        by = {d["id"]: d["price"] for d in r["project"]["doors"]}
        self.assertEqual(by["door_longhouse"], 750)        # square -> longhouse: first door
        self.assertGreater(by["door_kitchen"], by["door_longhouse"])

    def test_every_door_has_two_rooms_after(self):
        for k in ("imp_mustafar_m_lf_v2", "imp_origins_lf_v2"):
            P = self.res[k]["project"]
            fixed = {f["door"] for f in self.res[k]["fixed"] if f["fix"] == "opens"}
            self.assertTrue(fixed, k)
            for d in P["doors"]:
                if d["id"] in fixed:
                    self.assertEqual(len(set(d["opens"])), 2, (k, d["id"]))
                    self.assertTrue(d["zone_a"] and d["zone_b"])

    def test_every_door_has_slab_near_trigger(self):
        for k in KEYS:
            P = self.res[k]["project"]
            for d in P["doors"]:
                sl = M.door_slabs(P, d["id"])
                self.assertTrue(sl, (k, d["id"]))
                c = d["trigger"]["center"]
                if not any(f["door"] == d["id"] and f["fix"] == "report" for f in self.res[k]["fixed"]):
                    self.assertTrue(any(math.hypot(w["center"][0] - c[0], w["center"][1] - c[1]) <= DA.SLAB_FAR
                                        for w in sl), (k, d["id"]))

    def test_origins_slabs_moved(self):
        moved = [f for f in self.res["imp_origins_lf_v2"]["fixed"] if f["fix"] == "slab_moved"]
        self.assertGreaterEqual(len(moved), 1)

    def test_gap_doors_priced_like_their_door(self):
        for k in KEYS:
            P = self.res[k]["project"]
            by = {d["id"]: d for d in P["doors"]}
            for a in self.res[k]["added"]:
                d = by[a["door"]]
                if d.get("companion_of"):
                    self.assertEqual(d["price"], by[d["companion_of"]]["price"], (k, d["id"]))
                    self.assertEqual(len(d["opens"]), 2)
        self.assertGreaterEqual(len(self.res["imp_kino_lf_v2"]["added"]), 1)

    def test_no_new_unreachable(self):
        for k in KEYS:
            r = self.res[k]
            self.assertLessEqual(r["reach_after"]["unreachable"], r["reach_before"]["unreachable"], k)

    def test_ids_unique(self):
        for k in KEYS:
            P = self.res[k]["project"]
            ids = [o["id"] for lay in M.ALL_ID_LAYERS for o in P.get(lay, []) if isinstance(o, dict) and "id" in o]
            self.assertEqual(len(ids), len(set(ids)), k)

    def test_plan_door_restored(self):
        P = M.load_project(PATH["imp_harvest_lf_v2"])
        P["doors"] = [d for d in P["doors"] if d["id"] != "door_mill"]
        P["walls"] = [w for w in P["walls"] if not (w.get("purpose") == "door" and w.get("targetname") == "door_mill")]
        plan = os.path.join(MAPS, "imp_harvest_lf_v2_plan.json")
        r = DA.propose(P, log=quiet, plan_path=plan, gaps=False)
        got = [a for a in r["added"] if a["door"] == "door_mill"]
        self.assertEqual(len(got), 1)
        zone = {x["id"]: x["zone"] for x in P["rooms"]}
        # the mill side is in mill_zone; the fields side is the level-fit split piece fields_1 (zone_fields_1)
        self.assertIn("mill_zone", {zone[x] for x in got[0]["opens"]})
        self.assertTrue(any(x.startswith("fields") for x in got[0]["opens"]), got[0]["opens"])
        self.assertEqual(got[0]["price"], 1000)            # BO3 zombie_cost kept

    def test_survival_doors_free(self):
        P = M.load_project(PATH["imp_harvest_lf_v2"])
        c7 = M.to_bo7(P, *P["anchor_bo3"])
        P.setdefault("import", {})["arena"] = {"name": "test", "center": [c7[0], c7[1]], "radius": 100000}
        r = DA.propose(P, log=quiet, gaps=False)
        self.assertTrue(all(d["price"] == 0 for d in r["project"]["doors"]))
        P["import"]["arena"]["paid_doors"] = True
        r = DA.propose(P, log=quiet, gaps=False)
        self.assertTrue(all(d["price"] > 0 for d in r["project"]["doors"]))
        P["import"]["arena"] = {"name": "test", "center": [c7[0] + 500000, c7[1]], "radius": 1000}
        r = DA.propose(P, log=quiet, gaps=False)
        self.assertTrue(all(d["price"] > 0 for d in r["project"]["doors"]))

    def test_write_copy_only(self):
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "k_doors.json")
            r = DA.propose(PATH["imp_kino_lf_v2"], dry_run=False, out=out, log=quiet)
            self.assertEqual(r["written"], os.path.abspath(out))
            P = M.load_project(out)
            self.assertEqual(len(P["doors"]), r["doors_after"])
            with self.assertRaises(ValueError):
                DA.propose(PATH["imp_kino_lf_v2"], dry_run=False, out=PATH["imp_kino_lf_v2"], log=quiet)


class Coop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.md5 = {k: _md5(p) for k, p in PATH.items()}
        cls.res = {k: CC.check(PATH[k], log=quiet) for k in KEYS}
        cls.fix = {k: CC.fix_spawns(PATH[k], log=quiet) for k in KEYS}

    @classmethod
    def tearDownClass(cls):
        for k, p in PATH.items():
            assert _md5(p) == cls.md5[k], "source project changed: " + k

    def codes(self, r, level=None):
        return [i["code"] for i in r["issues"] if level is None or i["level"] == level]

    def test_shape(self):
        for k in KEYS:
            r = self.res[k]
            for key in ("ok", "summary", "issues", "spawns", "start", "items", "doors", "arena"):
                self.assertIn(key, r)
            self.assertGreater(r["start"]["free_floor"], 0, k)

    def test_found_problems(self):
        self.assertIn("spawns_close", self.codes(self.res["imp_harvest_lf_v2"], "error"))
        for k in ("imp_mustafar_m_lf_v2", "imp_kino_lf_v2", "imp_origins_lf_v2"):
            self.assertIn("few_spawns", self.codes(self.res[k], "error"))

    def test_items_reachable(self):
        for k in KEYS:
            it = self.res[k]["items"]
            self.assertEqual(it["reachable"] + len(it["unreachable"]), it["total"])

    def test_fix_spawns_spread(self):
        for k in KEYS:
            f = self.fix[k]
            self.assertEqual(f["short"], 0, k)
            P = f["project"]
            grp = P["player_spawns"][:4]
            for i, a in enumerate(grp):
                for b in grp[i + 1:]:
                    self.assertGreaterEqual(math.hypot(a["pos"][0] - b["pos"][0], a["pos"][1] - b["pos"][1]),
                                            CC.SPREAD, k)
                self.assertTrue(M.room_at(P["rooms"], a["pos"][0], a["pos"][1]), k)
            r = CC.check(P, log=quiet)
            self.assertFalse({"few_spawns", "spawns_close", "spawn_in_wall", "spawn_off_nav"}
                             & set(self.codes(r, "error")), (k, self.codes(r, "error")))
            self.assertEqual(len({s["id"] for s in P["player_spawns"]}), len(P["player_spawns"]))

    def test_fix_spawns_dry_and_copy(self):
        self.assertIsNone(self.fix["imp_kino_lf_v2"]["written"])
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "k_coop.json")
            f = CC.fix_spawns(PATH["imp_kino_lf_v2"], out=out, dry_run=False, log=quiet)
            self.assertEqual(len(M.load_project(out)["player_spawns"]), 1 + len(f["added"]))

    def test_players_param(self):
        r = CC.check(PATH["imp_harvest_lf_v2"], players=2, log=quiet)
        self.assertEqual(len(r["spawns"]["group"]), 2)
        f = CC.fix_spawns(PATH["imp_kino_lf_v2"], players=6, log=quiet)
        self.assertEqual(len(f["kept"]) + len(f["added"]) + f["short"], 6)

    def test_arena(self):
        P = M.load_project(PATH["imp_kino_lf_v2"])
        c7 = M.to_bo7(P, *P["anchor_bo3"])
        P.setdefault("import", {})["arena"] = {"name": "t", "center": [c7[0] + 900000, c7[1]], "radius": 2500}
        r = CC.check(P, log=quiet)
        self.assertIn("arena_outside", self.codes(r, "error"))
        self.assertFalse(r["arena"]["fits"])
        P["import"]["arena"]["center"] = [c7[0], c7[1]]
        r = CC.check(copy.deepcopy(P), log=quiet)
        self.assertNotIn("arena_outside", self.codes(r, "error"))


if __name__ == "__main__":
    unittest.main()
