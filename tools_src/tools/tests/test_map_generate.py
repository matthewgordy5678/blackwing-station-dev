"""Tests for tools/map_generate.py (Map Maker starter layout generator).

    py -3.12 -m unittest tools/tests/test_map_generate.py -v      (from blackwing_bo7_prototype)

Every style x size on Ashes (zm_sat_firefly, fast: no host search) + one host_wizard pick. Writes only into a temp
folder; data\\maps is never written (save tests use out= / a patched MAPS_DIR).
"""
import os as _bw_os, unittest as _bw_ut
if not _bw_os.environ.get("BW_SLOW_TESTS"):  # FULL-SUITE-HANG-015 (Claude 4): >100 s real-data test
    raise _bw_ut.SkipTest("slow real-data test, set BW_SLOW_TESTS=1 to run")
import json
import os
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import map_generate as G  # noqa: E402
import map_maker_core as M  # noqa: E402
import map_reach as MR  # noqa: E402

HOST = "zm_sat_firefly"
SEED = 5


class AllStyles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Keep this assertion isolated from unrelated map imports/builds that
        # may legitimately update the shared data/maps folder while the full
        # suite is running in parallel with another development session.
        cls._maps_dir_original = M.MAPS_DIR
        cls._maps_dir_tmp = tempfile.TemporaryDirectory(prefix="map_generate_maps_")
        try:
            M.MAPS_DIR = cls._maps_dir_tmp.name
            cls.maps_before = set(os.listdir(M.MAPS_DIR))
            cls.res = {}
            for st in G.STYLES:
                for sz in G.SIZES:
                    cls.res[(st, sz)] = G.generate(st, sz, seed=SEED, host=HOST, log=None)
        except BaseException:
            M.MAPS_DIR = cls._maps_dir_original
            cls._maps_dir_tmp.cleanup()
            raise

    @classmethod
    def tearDownClass(cls):
        try:
            M.MAPS_DIR = cls._maps_dir_original
        finally:
            cls._maps_dir_tmp.cleanup()

    def test_valid_json_project(self):
        for k, p in self.res.items():
            q = json.loads(json.dumps(p))
            self.assertEqual(q["format"], "blackwing_map_maker", k)
            self.assertEqual(q["bo7map"], HOST, k)
            for lay in ("rooms", "walls", "doors", "pads", "buys", "perks", "zombie_spawns", "player_spawns", "props"):
                self.assertIsInstance(q[lay], list, (k, lay))
            self.assertNotIn("_mouths", q, k)
            for w in q["walls"]:
                self.assertEqual(len(w["center"]), 3)
                self.assertEqual(len(w["half"]), 3)
                self.assertLess(w["band"][0], w["band"][1])
                self.assertIn(w["purpose"], ("wall", "door", "block", "platform"))

    def test_checks_ok(self):
        for k, p in self.res.items():
            ck = p["generate"]["checks"]
            self.assertTrue(ck["ok"], (k, {x: ck[x] for x in ("unreachable", "overlaps", "duplicates", "over_limit",
                                                                "validate_bad")}, ck["budget"]["counts"]))

    def test_all_rooms_reachable(self):
        for k, p in self.res.items():
            rm = MR.reach_map(p)
            self.assertEqual(rm["counts"]["unreachable"], 0, k)

    def test_no_overlaps_unique_ids(self):
        for k, p in self.res.items():
            self.assertEqual(G.overlaps(p), [], k)
            self.assertEqual(G.duplicate_ids(p), [], k)

    def test_budget(self):
        for k, p in self.res.items():
            ck = p["generate"]["checks"]
            self.assertEqual(ck["budget"]["counts"]["red"], 0, k)
            self.assertLessEqual(max(ck["room_tiles"].values()), ck["tile_limit"], k)
            self.assertLessEqual(ck["tile_limit"], G.TILE_BUDGET)

    def test_gameplay_pieces(self):
        for k, p in self.res.items():
            st, sz = k
            self.assertGreaterEqual(len(p["player_spawns"]), 4, k)
            paps = [b for b in p["buys"] if b["kind"] == "pap"]
            self.assertEqual(len(paps), 1, k)
            moved = (p["generate"].get("host_navmesh") or {}).get("pap_moved")      # 12-01 h3: PaP room off navmesh
            self.assertEqual(paps[0]["room"], moved["to"] if moved else p["generate"]["nodes"]["pap"]["room"], k)
            self.assertGreaterEqual(sum(1 for b in p["buys"] if b["kind"] == "mystery box"), 2, k)
            self.assertGreaterEqual(sum(1 for b in p["buys"] if b["kind"] == "wall-buy"), 3, k)
            self.assertGreaterEqual(len(p["perks"]), G.BUY_COUNTS[sz]["perks"] // 2, k)
            for d in p["doors"]:
                self.assertIn(d["price"], (750, 1000, 1250, 1500), (k, d["id"]))
                self.assertEqual(len(d["opens"]), 2, (k, d["id"]))
            self.assertTrue(any(d["price"] == 750 for d in p["doors"]), k)
            rooms = [r for r in p["rooms"] if not r["id"].startswith("way_")]
            for r in rooms:
                self.assertTrue(any(z["room"] == r["id"] for z in p["zombie_spawns"]), (k, r["id"]))
            if st == "multi_level":
                self.assertGreaterEqual(len({r["level"] for r in p["rooms"]}), 2, k)
                self.assertTrue(p["pads"], k)

    def test_sizes_grow(self):
        for st in G.STYLES:
            n = [len([r for r in self.res[(st, sz)]["rooms"] if not r["id"].startswith("way_")]) for sz in G.SIZES]
            self.assertLessEqual(n[0], n[1], st)
            self.assertLess(n[0], n[2], st)

    def test_kit_mix_uses_kits(self):
        kits = [v for v in self.res[("kit_mix", "medium")]["generate"]["nodes"].values() if v.get("kit")]
        self.assertTrue(kits)

    def test_no_files_written(self):
        self.assertEqual(set(os.listdir(M.MAPS_DIR)), self.maps_before)


class Misc(unittest.TestCase):
    def test_seed_repeatable(self):
        a = G.generate("linear", "small", seed=99, host=HOST, log=None, checks=False)
        b = G.generate("linear", "small", seed=99, host=HOST, log=None, checks=False)
        self.assertEqual([r["bounds"] for r in a["rooms"]], [r["bounds"] for r in b["rooms"]])
        self.assertEqual(len(a["walls"]), len(b["walls"]))

    def test_bad_args(self):
        with self.assertRaises(ValueError):
            G.graph("maze", "small")
        with self.assertRaises(ValueError):
            G.graph("classic", "huge")

    def test_save_never_overwrites(self):
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "x.json")
            G.generate("hub", "small", seed=3, host=HOST, log=None, checks=False, out=out)
            self.assertTrue(os.path.isfile(out))
            with self.assertRaises(FileExistsError):
                G.generate("hub", "small", seed=3, host=HOST, log=None, checks=False, out=out)
            old = M.MAPS_DIR
            M.MAPS_DIR = td
            try:
                open(os.path.join(td, "imp_t.json"), "w").close()
                self.assertEqual(G.unique_key("imp_t"), "imp_t_2")
                p = G.generate("hub", "small", seed=3, host=HOST, name="t", log=None, checks=False, save=True)
                self.assertEqual(p["map"], "imp_t_2")
                self.assertEqual(os.path.getsize(os.path.join(td, "imp_t.json")), 0)
            finally:
                M.MAPS_DIR = old

    def test_host_pick(self):
        p = G.generate("classic", "small", seed=2, log=None)
        h = p["generate"]["host"]
        self.assertIn(p["bo7map"], ("zm_sat_hornet", "zm_sat_firefly", "zm_sat_mantis", "zm_sat_ruby", "zm_sat_locust"))
        self.assertTrue(h["how"])
        self.assertTrue(p["generate"]["checks"]["ok"])

    def test_host_navmesh_check(self):
        """12-01 h3: hub large on auto host put the PaP room off Astra's navmesh; the generator now tries the own
        anchor / next host and, failing that, moves the PaP into the deepest room on the navmesh"""
        p = G.generate("hub", "large", seed=5, log=None)
        hn = p["generate"]["host_navmesh"]
        self.assertEqual(hn["critical"], [], hn)
        self.assertGreaterEqual(len(hn["tried"]), 1)
        pap = [b for b in p["buys"] if b["kind"] == "pap"][0]
        nc = G.nav_check(p)
        self.assertGreaterEqual(nc["per_room"][pap["room"]], G.NAV_ROOM_MIN)
        self.assertGreaterEqual(nc["per_room"][nc["start_room"]], G.NAV_ROOM_MIN)


if __name__ == "__main__":
    unittest.main()
