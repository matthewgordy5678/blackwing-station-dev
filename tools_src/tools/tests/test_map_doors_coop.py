"""Tests for tools/map_doors_auto.py and tools/map_coop_check.py (Map Maker doors + co-op check).

    py -3.12 -m unittest tools/tests/test_map_doors_coop.py -v      (from blackwing_bo7_prototype)

Reads the real projects (imp_harvest_lf_v2, imp_mustafar_m_lf_v2, imp_kino_lf_v2, imp_origins_lf_v2); writes only into
a temp folder. The game and the project files are never touched (md5 checked).
"""
import os as _bw_os, unittest as _bw_ut
if not _bw_os.environ.get("BW_SLOW_TESTS"):  # FULL-SUITE-HANG-015 (Claude 4): >100 s real-data test
    raise _bw_ut.SkipTest("slow real-data test, set BW_SLOW_TESTS=1 to run")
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
import map_import as MI  # noqa: E402
import map_maker_core as M  # noqa: E402
from bo7_native import modular_room_adapter as MRA  # noqa: E402
from startroom import make_startroom as SR  # noqa: E402

MAPS = os.path.join(PROTO, "data", "maps")
KEYS = ["imp_harvest_lf_v2", "imp_mustafar_m_lf_v2", "imp_kino_lf_v2", "imp_origins_lf_v2"]
PATH = {k: os.path.join(MAPS, k + ".json") for k in KEYS}
quiet = lambda *a, **k: None  # noqa: E731


def _md5(p):
    with open(p, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


class Doors(unittest.TestCase):
    def test_map_import_runtime_rows_share_anchor_offset_scale_and_deferred_yaw(self):
        project = {
            "map": "fixture", "anchor_bo3": [100, 200, 30], "anchor_bo7": [500, 600, 700], "yaw": 90,
            "coordinate_transform": {"position_offset": [5, -3, 2], "unit_scale": 2},
            "import": {"units": "in"},
            "player_spawns": [{"id": "spawn", "pos": [110, 220, 50], "yaw": 30}],
            "doors": [{"id": "door1", "trigger": {"center": [110, 220, 50]},
                       "opens": ["room_a", "room_b"]}],
            "rooms": [],
        }
        self.assertEqual(MI._runtime_default_anchor(project), (505.0, 597.0, 702.0))
        self.assertEqual(MI._runtime_local_point(project, [110, 220, 50]), (20.0, 40.0, 40.0))
        self.assertEqual(MI.player_spawn_rows(project), ["20.0,40.0,40.0,30"])
        door_rows, _ = MI.connection_rows(project)
        self.assertEqual(door_rows, ["door|door1|room_a|room_b|20.0|40.0|40.0"])
        contract = MI._runtime_transform_contract(project)
        self.assertEqual(contract["runtime_yaw_source"], "geo_fixture_yaw")
        self.assertEqual(contract["offset_encoding"], "source_origin_relative_scaled; runtime yaw deferred")
        self.assertFalse(contract["runtime_alignment_verified"])

    def test_startroom_room_graph_connects_rooms_across_door_even_across_zones(self):
        project = {
            "rooms": [
                {"id": "start", "zone": "zone_a", "bounds": {"x0": 0, "y0": 0, "x1": 288, "y1": 128,
                                                                        "floor_z": 0}},
                {"id": "beyond_door", "zone": "zone_b", "bounds": {"x0": 352, "y0": 0, "x1": 640,
                                                                          "y1": 128, "floor_z": 0}},
                {"id": "isolated", "zone": "zone_c", "bounds": {"x0": 800, "y0": 0, "x1": 928,
                                                                        "y1": 128, "floor_z": 0}},
            ],
            "doors": [{"id": "door_start_b", "trigger": {"center": [320, 64, 48],
                                                               "half": [16, 24, 48]}}],
        }
        graph = SR.links(project)
        self.assertEqual(graph["start"], {"beyond_door"})
        self.assertEqual(graph["beyond_door"], {"start"})
        self.assertEqual(graph["isolated"], set())

    def test_startroom_alignment_report_uses_shared_transform_without_mutating_input(self):
        project = {
            "map": "alignment_fixture", "anchor_bo3": [0, 0, 0], "anchor_bo7": [100, 200, 300], "yaw": 90,
            "import": {"units": "in"},
            "rooms": [{"id": "r1", "bounds": {"x0": 0, "y0": 0, "x1": 128, "y1": 128,
                                                   "floor_z": 0, "ceiling_z": 128}}],
            "walls": [{"id": "wall1", "purpose": "wall", "bounds": [-8, -64, 0, 8, 64, 128]}],
            "collision_brushes": [{"id": "col1", "brush_id": "wall1",
                                   "bounds": [-8, -64, 0, 8, 64, 128]}],
            "doors": [{"id": "door1", "opens": ["r1"],
                       "trigger": {"center": [0, 0, 48], "half": [8, 24, 48]}}],
            "player_spawns": [{"id": "spawn1", "room": "r1", "pos": [16, 0, 8]}],
            "zombie_spawns": [{"id": "zspawn1", "room": "r1", "pos": [32, 0, 8]}],
            "navigation_waypoints": [{"id": "nav1", "room": "r1", "pos": [48, 0, 8]}],
            "perks": [{"id": "perk1", "room": "r1", "pos": [64, 0, 8]}],
            "lights": [{"id": "light1", "origin": [16, 0, 48], "radius": 128,
                        "intensity": 2, "color": [1, 0.4, 0.1]}],
            "props": [{"id": "prop1", "model": "mustafar_prop", "origin": [80, 0, 8],
                       "angles": "0 15 0", "modelscale_vec": "1 2 1"}],
        }
        source_copy = copy.deepcopy(project)
        preview = SR.coordinate_alignment_preview(project)
        self.assertEqual(project, source_copy)
        self.assertEqual(preview["status"], "offline_estimates_only")
        self.assertFalse(preview["runtime_verified"])
        self.assertEqual(preview["coordinate_transform"]["schema"],
                         "blackwing.map-coordinate-transform/1")
        self.assertEqual(preview["alignment_audit"]["status"], "offline_estimates_only")

        generated_copy = copy.deepcopy(project)
        attached = SR.attach_coordinate_contract(generated_copy)
        self.assertFalse(attached["runtime_verified"])
        self.assertFalse(generated_copy["coordinate_transform"]["runtime_anchor_is_player_relative"])
        transformed = MRA.transform_map_maker_project(
            project, M._project_coordinate_transform(project))
        self.assertEqual(transformed["player_spawns"][0]["pos"], [100.0, 216.0, 308.0])
        self.assertEqual(transformed["navigation_waypoints"][0]["pos"], [100.0, 248.0, 308.0])
        self.assertEqual(transformed["props"][0]["origin"], [100.0, 280.0, 308.0])
        self.assertEqual(transformed["props"][0]["modelscale_vec"], "1 2 1")

    def test_map_maker_core_uses_shared_map_coordinate_transform(self):
        project = {"anchor_bo3": [10, 20, 30], "anchor_bo7": [100, 200, 300], "yaw": 90,
                   "coordinate_transform": {"position_offset": [5, -3, 2], "unit_scale": 2},
                   "import": {"units": "in"}}
        host_anchor = M.to_bo7(project, 10, 20, 30)
        self.assertEqual(host_anchor, (105.0, 197.0, 302.0))
        transformed = M.to_bo7(project, 11, 22, 34)
        self.assertEqual(transformed, (101.0, 199.0, 310.0))
        for got, expected in zip(M.from_bo7(project, *transformed), (11.0, 22.0, 34.0)):
            self.assertAlmostEqual(got, expected)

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
