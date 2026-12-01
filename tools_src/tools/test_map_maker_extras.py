"""unit tests for room_kits.py, budget_heatmap.py, minimap_preview.py (py -3.12 -m unittest test_map_maker_extras)"""
import copy
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import map_maker_core as M  # noqa: E402
import room_kits as RK  # noqa: E402
import budget_heatmap as BH  # noqa: E402
import minimap_preview as MP  # noqa: E402
import dedupe_room_ids as DD  # noqa: E402

HARVEST = os.path.join(M.MAPS_DIR, "harvest.json")


class RoomKits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proj = M.load_project(HARVEST)
        cls.kit = RK.save_kit(cls.proj, ["barn"], "t_barn", ["Test"], write=False)

    def test_rot(self):
        self.assertEqual(RK._rot_xy(1, 0, 1), (0, 1))
        self.assertEqual(RK._rot_xy(1, 0, 2), (-1, 0))
        pk = {"room": {"bounds": {"x0": 0, "x1": 100, "y0": 0, "y1": 10}},
              "layers": {"walls": [{"center": [50, 0, 0], "half": [50, 8, 100], "floor_side": [1, 1]}],
                         "props": [{"pos": [10, 5, 0], "yaw": 300}]}}
        RK._rotate_packet(pk, 1)
        b = pk["room"]["bounds"]
        self.assertEqual((b["x0"], b["x1"], b["y0"], b["y1"]), (-10, 0, 0, 100))
        w = pk["layers"]["walls"][0]
        self.assertEqual(w["half"][:2], [8, 50])
        self.assertEqual(w["floor_side"], [0, -1])     # floor on +Y side -> after +90 on the -X side
        self.assertEqual(pk["layers"]["props"][0]["yaw"], 30.0)

    def test_kit_relative(self):
        k = self.kit
        self.assertEqual(k["schema"], RK.KIT_SCHEMA)
        b = k["packets"][0]["room"]["bounds"]
        self.assertAlmostEqual((b["x0"] + b["x1"]) / 2, 0.0)
        self.assertAlmostEqual(b["floor_z"], 0.0)
        self.assertEqual(k["tags"], ["test"])
        self.assertGreater(k["counts"]["props"], 0)

    def test_place_rotated(self):
        src = copy.deepcopy(self.proj)
        far = max(r["bounds"]["x1"] for r in src["rooms"]) + 6000
        draft, rep = RK.place_kit(src, self.kit, (far, 0, 100), yaw=90)
        self.assertEqual(src, self.proj, "the source project must not change")
        self.assertEqual(len(draft["rooms"]), len(src["rooms"]) + 1)
        new = [r for r in draft["rooms"] if r["id"] == rep["rooms"][0][1]][0]
        nb, kb = new["bounds"], self.kit["packets"][0]["room"]["bounds"]
        self.assertAlmostEqual(nb["x1"] - nb["x0"], kb["y1"] - kb["y0"])     # 90 degrees: width <-> depth
        self.assertAlmostEqual((nb["x0"] + nb["x1"]) / 2, far)
        self.assertAlmostEqual(nb["floor_z"], 100)
        self.assertEqual(rep["counts"]["props"], self.kit["counts"]["props"])
        self.assertFalse(DD.duplicates(draft))
        for layer in M.ALL_ID_LAYERS:
            ids = [o["id"] for o in draft.get(layer, []) if isinstance(o, dict) and "id" in o]
            self.assertEqual(len(ids), len(set(ids)), layer)
        self.assertIsNotNone(rep["tiles"][new["id"]])
        self.assertTrue(draft["map"].endswith("_kit"))

    def test_overlap_and_yaw(self):
        b = self.proj["rooms"][0]["bounds"]
        with self.assertRaises(ValueError):
            RK.place_kit(self.proj, self.kit, ((b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2, b["floor_z"]))
        with self.assertRaises(ValueError):
            RK.place_kit(self.proj, self.kit, (99999, 0, 0), yaw=45)

    def test_seeds_listed(self):
        names = {k["name"] for k in RK.list_kits()}
        for _f, _r, n, _t in RK.SEEDS:
            self.assertIn(n, names)
        self.assertEqual([k["name"] for k in RK.list_kits("mustafar")], ["mustafar_corridor"])


class Heatmap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = BH.compute(HARVEST)

    def test_numbers(self):
        r = self.res
        self.assertEqual(r["limits"]["work_cap"], r["limits"]["hard_cap"] - 80)
        f = r["fixed"]
        self.assertEqual(f["total"], f["host"] + f["machines"] + f["props"])
        for c in r["cells"].values():
            self.assertEqual(c["live"], f["total"] + c["tiles"] + c["look"])
            self.assertGreaterEqual(c["held"], c["live"])
        self.assertEqual(r["peak"], max(c["live"] for c in r["cells"].values()))
        self.assertEqual(sum(r["counts"].values()), len(r["cells"]))

    def test_png(self):
        with tempfile.TemporaryDirectory() as d:
            p = BH.render_png(self.res, os.path.join(d, "h.png"))
            self.assertGreater(os.path.getsize(p), 1000)


class Minimap(unittest.TestCase):
    def test_render(self):
        with tempfile.TemporaryDirectory() as d:
            r = MP.render(HARVEST, nav=False, out_dir=d)
            self.assertTrue(os.path.isfile(r["png"]))
            self.assertGreaterEqual(len(r["sheets"]), 1)
            self.assertTrue(all(os.path.isfile(s["png"]) for s in r["sheets"]))


if __name__ == "__main__":
    unittest.main()
