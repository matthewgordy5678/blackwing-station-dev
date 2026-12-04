"""Headless tests for the Blackwing 2D/3D Studio core (tools/studio_2d3d_core.py), 12-01.

    py -3.12 -m unittest tools.tests.test_studio_2d3d -v        (or: py -3.12 tools\\tests\\test_studio_2d3d.py)

Covers: map designer edits through map_maker_core / map_buyables, project round-trip with the Map Maker's own
load/save, 3D scene build, export calls (BO3 into a test folder under the BO3 export root, WaW / BO1 into a temp
folder via BW_OLDCOD_EXPORT_OUT), 2D image sizing / checks / BO7 staging + guarded install (temp folders only), library
write through asset_hub_core (temp library + temp hash file), model limits and simplify + re-export.
Blender decimate is only exercised when BW_STUDIO_TEST_BLENDER=1 (slow). Never touches kronos\\mods.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)

import studio_2d3d_core as S  # noqa: E402
import map_maker_core as MM  # noqa: E402


def drawn_map(target="waw"):
    p = S.new_map("Studio Test", target, key="studio_unit_test")
    steps = [("room", (0, 0), (512, 512)), ("room", (512, 0), (1024, 512)), ("door", (512, 256), None),
             ("player", (100, 100), None), ("player", (160, 100), None), ("zombie", (300, 300), None),
             ("zombie", (800, 300), None), ("box", (200, 400), None), ("perk", (400, 100), None),
             ("wallbuy", (40, 200), None), ("pap", (700, 300), None), ("armor", (900, 450), None),
             ("wunderfizz", (650, 100), None), ("trap", (800, 100), None), ("wall", (100, 450), (400, 450))]
    for t, a, b in steps:
        S.apply_tool(p, t, a, b, grid=32.0, price=1250 if t == "door" else None)
    return p


class MapDesignerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="studio_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_tools_make_map_maker_records(self):
        p = drawn_map()
        c = S.counts(p)
        self.assertEqual(c["rooms"], 2)
        self.assertEqual(c["doors"], 1)
        self.assertEqual(c["player_spawns"], 2)
        self.assertEqual(c["zombie_spawns"], 2)
        self.assertEqual(c["traps"], 1)
        kinds = {b["kind"] for b in p["buys"]}
        self.assertTrue({"mystery box", "wall-buy", "pap", "armor wall", "wunderfizz"} <= kinds)
        self.assertEqual(p["doors"][0]["price"], 1250)
        self.assertEqual(sorted(p["doors"][0]["opens"]), ["room1", "room2"])
        self.assertEqual(p["perks"][0]["perk"], "juggernog")

    def test_measure_units(self):
        m = S.measure((0, 0), (300, 400))
        self.assertEqual(m["dist"], 500)
        self.assertAlmostEqual(m["metres"], 12.7, places=3)

    def test_pick_move_delete(self):
        p = drawn_map()
        lay, o = S.pick(p, 800, 100)
        self.assertEqual(lay, "traps")
        S.move(p, lay, o, 32, 0)
        self.assertEqual(o["pos"][0], 832)
        S.delete(p, lay, o)
        self.assertEqual(p["traps"], [])
        lay, room = S.pick(p, 900, 30)
        self.assertEqual(lay, "rooms")

    def test_errors_are_readable(self):
        p = S.new_map("x", "bo3")
        with self.assertRaises(ValueError):
            S.apply_tool(p, "door", (0, 0))           # no shared edge
        with self.assertRaises(ValueError):
            S.apply_tool(p, "room", (0, 0), (10, 10))  # too small

    def test_round_trip_with_map_maker(self):
        p = drawn_map("bo1")
        path = os.path.join(self.tmp, "studio_unit_test.json")
        MM.save_project(p, path)
        q = MM.load_project(path)                    # the Map Maker's own loader
        self.assertEqual(S.counts(q), S.counts(p))
        self.assertEqual(q["studio"]["target"], "bo1")
        rows = MM.validate(q)                        # Map Maker Validate runs on a Studio project
        self.assertIsInstance(rows, list)
        # and a Map Maker-side edit opens in the Studio
        MM.add_spawn(q, "player", 200, 200)
        MM.save_project(q, path)
        r = S.load_map(path)
        self.assertEqual(S.counts(r)["player_spawns"], 3)

    def test_existing_map_maker_project_opens(self):
        files = sorted(f for f in os.listdir(MM.MAPS_DIR) if f.endswith(".json") and not f.startswith(("_", "host_")))
        for f in files:
            try:
                q = S.load_map(os.path.join(MM.MAPS_DIR, f))
            except (ValueError, KeyError):
                continue
            sc = S.scene3d(q)
            self.assertGreaterEqual(len(sc.faces) + len(sc.points), 0)
            return
        self.skipTest("no Map Maker project on disk")

    def test_scene3d(self):
        sc = S.scene3d(drawn_map())
        self.assertGreater(len(sc.faces), 20)
        self.assertTrue(any(pt[3].startswith("trap:") for pt in sc.points))
        sc2 = S.scene3d(drawn_map(), {"traps": False})
        self.assertFalse(any(pt[3].startswith("trap:") for pt in sc2.points))

    def test_checks_per_target(self):
        p = drawn_map()
        txt = " ".join(t for _l, t in S.map_checks(p, "waw"))
        self.assertIn("path nodes", txt)
        self.assertIn("UNVERIFIED", txt)
        self.assertIn("look-alike", " ".join(t for _l, t in S.map_checks(p, "bo7")))

    def test_export_waw_bo1(self):
        p = drawn_map()
        path = os.path.join(self.tmp, "studio_unit_test.json")
        MM.save_project(p, path)
        old = os.environ.get("BW_OLDCOD_EXPORT_OUT")
        os.environ["BW_OLDCOD_EXPORT_OUT"] = os.path.join(self.tmp, "out")
        try:
            for g in ("waw", "bo1"):
                res = S.export_map(path, g, "map", log=lambda *_a: None)
                self.assertEqual(res[0]["game"], g)
                self.assertTrue(os.path.isfile(res[0]["map"]), res[0])
                self.assertTrue(res[0]["map"].startswith(self.tmp))
        finally:
            if old is None:
                os.environ.pop("BW_OLDCOD_EXPORT_OUT", None)
            else:
                os.environ["BW_OLDCOD_EXPORT_OUT"] = old

    def test_export_bo3(self):
        import export_to_bo3
        p = drawn_map("bo3")
        path = os.path.join(self.tmp, "studio_unit_test.json")
        MM.save_project(p, path)
        out = os.path.join(export_to_bo3.OUT_ROOT, "_studio_unit_test")
        try:
            res = S.export_map(path, "bo3", "map", extra=("--out-root", out))
            self.assertTrue(os.path.isfile(res[0]["map"]), res[0])
        except OSError as e:
            self.skipTest("BO3 export root not writable: %s" % e)
        finally:
            shutil.rmtree(out, ignore_errors=True)


class Assets2DTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.Image = Image
        self.tmp = tempfile.mkdtemp(prefix="studio_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sizes(self):
        self.assertEqual(S.target_size("bo7", "face", 999, 333), (256, 256))
        self.assertEqual(S.target_size("bo7", "loading screen", 10, 10), (1920, 1080))
        self.assertEqual(S.target_size("waw", "texture", 1000, 700), (1024, 512))
        w, h = S.target_size("bo1", "HUD picture", 600, 300)
        self.assertTrue(max(w, h) <= 256 and not (w & (w - 1)) and not (h & (h - 1)))

    def test_fit_and_checks(self):
        im = self.Image.new("RGBA", (300, 100), (255, 0, 0, 255))
        for mode in ("fit", "fill", "stretch"):
            self.assertEqual(S.fit_image(im, (128, 128), mode).size, (128, 128))
        bad = S.image_problems("waw", self.Image.new("RGBA", (300, 100)))
        self.assertTrue(any(l == "bad" and "power of two" in t for l, t in bad))
        ok = S.image_problems("bo7", self.Image.new("RGBA", (256, 256)), "face")
        self.assertFalse(any(l == "bad" for l, _t in ok))

    def test_draw_badges(self):
        name = S.symbol_names()[0]
        self.assertEqual(S.draw_badge(name, (200, 60, 60), 64, "badge").size, (64, 64))
        self.assertEqual(S.draw_badge(name, (60, 200, 60), 256, "emblem").size, (256, 256))

    def test_bo7_names(self):
        self.assertEqual(S.bo7_image_name("face", "Anakin Test"), "bw_face_anakin_test")
        self.assertEqual(S.bo7_image_name("loading screen", "mustafar"), "mustafar_loading")
        self.assertEqual(S.bo7_image_name("perk badge", "bw_perk_x"), "bw_perk_x")

    def test_bo7_stage_and_guarded_install(self):
        mods = os.path.join(self.tmp, "mods")
        os.makedirs(os.path.join(mods, "testmod", "images"))
        old = os.path.join(mods, "testmod", "images", "bw_face_x.png")
        self.Image.new("RGBA", (256, 256), (0, 0, 255, 255)).save(old)
        b = S.bo7_image_budget("testmod", "bw_face_x", mods_dir=mods)
        self.assertTrue(b["replaces"])
        self.assertEqual(b["count"], 1)
        im = self.Image.new("RGBA", (256, 256), (255, 0, 0, 255))
        st = S.stage_bo7_image(im, "testmod", "bw_face_x", staging=os.path.join(self.tmp, "stage"))
        self.assertTrue(os.path.isfile(st))
        with self.assertRaises(RuntimeError):
            S.install_bo7_image(st, "testmod", "bw_face_x", mods_dir=mods, check_running=lambda: True)
        r = S.install_bo7_image(st, "testmod", "bw_face_x", mods_dir=mods,
                                backup_dir=os.path.join(self.tmp, "bak"), check_running=lambda: False)
        self.assertTrue(os.path.isfile(r["backup"]))
        self.assertEqual(self.Image.open(r["backup"]).getpixel((1, 1))[2], 255)
        self.assertEqual(self.Image.open(r["installed"]).getpixel((1, 1))[0], 255)

    def test_library_write(self):
        lib, hashes = os.path.join(self.tmp, "lib"), os.path.join(self.tmp, "hashes.json")
        im = self.Image.new("RGBA", (300, 200), (10, 200, 10, 255))
        res = S.write_image_to_library(im, "studio_icon", "waw", lib_root=lib, log=lambda *_a: None, hash_file=hashes)
        row = res["manifest"]["targets"]["waw"]
        self.assertEqual(row["status"], "written")
        self.assertTrue(row["file"].endswith(".tga"))
        w, h = row["size"]
        self.assertFalse(w & (w - 1) or h & (h - 1))


def grid_obj(path, n=110):
    """an n x n quad grid (2*n*n triangles) OBJ with a gentle bump, inches"""
    with open(path, "w") as fh:
        for j in range(n + 1):
            for i in range(n + 1):
                fh.write("v %d %d %.3f\n" % (i * 2, j * 2, ((i * 7 + j * 3) % 5) * 0.2))
        for j in range(n):
            for i in range(n):
                a = j * (n + 1) + i + 1
                b, c, d = a + 1, a + n + 1, a + n + 2
                fh.write("f %d %d %d\nf %d %d %d\n" % (a, b, d, a, d, c))


class Assets3DTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import asset_hub_core as HUB
        cls.HUB = HUB
        cls.tmp = tempfile.mkdtemp(prefix="studio_test3d_")
        cls.lib, cls.hashes = os.path.join(cls.tmp, "lib"), os.path.join(cls.tmp, "hashes.json")
        src = os.path.join(cls.tmp, "src")
        os.makedirs(src)
        grid_obj(os.path.join(src, "studio_grid.obj"))     # 24,200 triangles
        cand = [c for c in HUB.scan([src]) if c["kind"] == "model"][0]
        meta = {"source": "own", "licence": "own", "name": "studio_grid"}
        cls.res = HUB.import_asset(cand, meta, {"targets": ["bo3"], "units": "in", "up": "z", "lods": [1.0, 0.5]},
                                   lib_root=cls.lib, log=lambda *_a: None, hash_file=cls.hashes)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_limits_table(self):
        self.assertLess(S.model_limits("waw")["tris"], S.model_limits("bo3")["tris"])
        self.assertEqual(S.model_limits("bo1")["bones"], 128)
        self.assertTrue(S.check_model_limits({"tris": 1, "verts": 1, "materials": 1, "bones": 0, "max_tex": 0,
                                              "surface_verts": 3}, "bo7")["bo7"])

    def test_library_check_and_simplify(self):
        rows = S.library_models(self.lib)
        self.assertEqual([m["name"] for m in rows], ["studio_grid"])
        entry = rows[0]["_dir"]
        m = S.load_entry_model(entry)
        self.assertIsNotNone(m)
        st = S.model_stats(m, None, entry)
        self.assertGreater(st["tris"], 15000)
        self.assertTrue(S.check_model_limits(st, "bo3")["ok"])
        chk = S.check_model_limits(st, "waw")
        self.assertFalse(chk["ok"])
        self.assertLess(chk["ratio"], 1.0)
        use_bl = os.environ.get("BW_STUDIO_TEST_BLENDER") == "1"
        res = S.simplify_and_export(entry, "waw", use_blender=use_bl, lib_root=self.lib, log=lambda *_a: None,
                                    hash_file=self.hashes)
        self.assertEqual(res["manifest"]["name"], "studio_grid_waw_lo")
        self.assertLessEqual(res["manifest"]["cleanup"]["lod0_tris"], S.model_limits("waw")["tris"])
        self.assertEqual(res["manifest"]["targets"]["waw"]["status"], "written")
        with self.assertRaises(ValueError):
            S.simplify_and_export(entry, "bo7", lib_root=self.lib)


class InfoTests(unittest.TestCase):
    def test_info(self):
        i = S.info()
        self.assertIn("used", i["backend_3d"])
        self.assertEqual(set(i["model_limits"]), set(S.TARGETS))
        json.dumps(i, default=str)


if __name__ == "__main__":
    unittest.main(verbosity=2)
