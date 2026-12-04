"""Tests for the Blackwing Texture Tool (tools/texture_core.py + texture_tool.pyw import).
Run: py -3.12 tools\\tests\\test_texture_tool.py"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import texture_core as TC  # noqa: E402
import bo3_map_checker as CHK  # noqa: E402


def save(path, arr, mode=None):
    Image.fromarray(np.asarray(arr, dtype=np.uint8), mode).save(path)
    return path


def read_bytes(path):
    with open(path, "rb") as stream:
        return stream.read()


def read_text(path, encoding="utf-8"):
    with open(path, encoding=encoding) as stream:
        return stream.read()


def image_size(path):
    with Image.open(path) as image:
        return image.size


def image_array(path, mode=None):
    with Image.open(path) as image:
        if mode:
            image = image.convert(mode)
        return np.asarray(image).copy()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bw_tex_")
        self.inp = os.path.join(self.tmp, "in")
        os.makedirs(self.inp)
        self.rng = np.random.default_rng(7)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def rgb(self, name, w=128, h=128):
        return save(os.path.join(self.inp, name), (self.rng.random((h, w, 3)) * 255))


class Naming(unittest.TestCase):
    def test_owner_suffixes(self):
        self.assertEqual(TC.split_role("zm_mus_floor_c"), ("zm_mus_floor", "colour"))
        self.assertEqual(TC.split_role("zm_mus_floor_n"), ("zm_mus_floor", "normal"))
        self.assertEqual(TC.split_role("zm_mus_floor_g"), ("zm_mus_floor", "gloss"))
        self.assertEqual(TC.split_role("console_1_e"), ("console_1", "emissive"))
        self.assertEqual(TC.split_role("Rock_Roughness_2k")[1], "roughness")
        self.assertEqual(TC.split_role("Rock_NormalGL")[1], "normal")
        self.assertEqual(TC.split_role("plank_metallic")[1], "metal")
        self.assertEqual(TC.split_role("barrel")[1], None)

    def test_owner_name(self):
        self.assertEqual(TC.owner_name("Metal Plate-01", "zm_mus"), "zm_mus_metal_plate_01")
        self.assertEqual(TC.owner_name("i_zm_x_crate"), "zm_x_crate")
        self.assertEqual(TC.owner_name("zm_mus_a", "zm_mus_"), "zm_mus_a")

    def test_rename_plan(self):
        plan = dict((os.path.basename(a), b) for a, b in TC.rename_plan(
            [r"C:\x\Rock_albedo.png", r"C:\x\Rock_roughness.png", r"C:\x\Rock_normal.png"], "zm_t"))
        self.assertEqual(plan["Rock_albedo.png"], "zm_t_rock_c.png")
        self.assertEqual(plan["Rock_roughness.png"], "zm_t_rock_r.png")
        self.assertEqual(plan["Rock_normal.png"], "zm_t_rock_n.png")

    def test_surface_guess(self):
        self.assertEqual(TC.guess_surface("zm_kyber_lava_crust"), "rock")
        self.assertEqual(TC.guess_surface("crate_wood"), "wood")


class Targets(unittest.TestCase):
    def test_limits(self):
        self.assertEqual(TC.TARGETS["bo3"]["hard"], 8192)
        self.assertEqual(TC.TARGETS["bo3"]["recommended"], 2048)
        self.assertEqual(TC.TARGETS["waw"]["hard"], 2048)
        self.assertEqual(TC.TARGETS["bo1"]["hard"], 2048)
        self.assertIsNone(TC.TARGETS["bo7"]["gdt"])

    def test_sizes(self):
        self.assertEqual(TC.target_size(1000, 600, "bo3", 2048), (1024, 512))
        self.assertEqual(TC.target_size(8192, 8192, "waw"), (2048, 2048))
        self.assertEqual(TC.target_size(16384, 1024, "bo3", 99999)[0], 8192)
        self.assertEqual(TC.target_size(300, 200, "bo3", 2048, "ceil"), (512, 256))
        w, h = TC.target_size(300, 150, "bo7")      # UI keeps its aspect
        self.assertEqual((w % 4, h % 4), (0, 0))
        self.assertAlmostEqual(w / h, 2.0, delta=0.05)


class BO7NameSearch(unittest.TestCase):
    def test_search_returns_read_only_evidence(self):
        class FakeDB:
            path = "fixture.gwi"

            def find(self, query, kind=None, on_map=None, limit=None):
                self.args = (query, kind, on_map, limit)
                return [("image", "wall_a", ["zm_sat_firefly.ff"])]

        fake = FakeDB()
        with patch("bo7_zone_db.ZoneDB", return_value=fake):
            result = TC.find_bo7_assets("wall", "image", "zm_sat_firefly", "fixture.gwi", 12)
        self.assertEqual(fake.args, ("wall", "image", "zm_sat_firefly", 12))
        self.assertEqual(result["matches"][0]["name"], "wall_a")
        self.assertFalse(result["matches"][0]["runtime_loaded_verified"])
        self.assertFalse(result["matches"][0]["world_texture_replacement_verified"])
        self.assertIn("does not prove", result["note"])

    def test_search_rejects_invalid_type_and_limit(self):
        with self.assertRaises(ValueError):
            TC.find_bo7_assets("wall", "stringtable", index_path="fixture.gwi")
        with self.assertRaises(ValueError):
            TC.find_bo7_assets("wall", "image", index_path="fixture.gwi", limit=5000)


class CamoMaker(Base):
    def test_prepare_and_validate_pack_preserves_original_bytes(self):
        src = self.rgb("weapon_camo.png", 64, 32)
        with open(src, "rb") as stream:
            before = stream.read()
        pack = os.path.join(self.tmp, "pack")
        report = TC.prepare_camo_package([src], pack)
        self.assertTrue(report["valid"])
        self.assertEqual(report["asset_count"], 1)
        self.assertFalse(report["installed"])
        self.assertFalse(report["verified_in_game"])
        self.assertTrue(report["assets"][0]["sha256"])
        self.assertTrue(report["assets"][0]["preview_available"])
        with open(os.path.join(pack, "Camos", "weapon_camo.png"), "rb") as stream:
            self.assertEqual(stream.read(), before)

    def test_duplicate_and_unsupported_sources_are_rejected(self):
        one_dir = os.path.join(self.tmp, "one")
        two_dir = os.path.join(self.tmp, "two")
        os.makedirs(one_dir)
        os.makedirs(two_dir)
        one = save(os.path.join(one_dir, "Skin.PNG"), np.zeros((8, 8, 3)))
        two = save(os.path.join(two_dir, "skin.png"), np.ones((8, 8, 3)) * 255)
        with self.assertRaisesRegex(TC.CamoPackageError, "filename conflict"):
            TC.prepare_camo_package([one, two], os.path.join(self.tmp, "dupe"))
        bad = os.path.join(one_dir, "skin.jpg")
        save(bad, np.zeros((8, 8, 3)))
        with self.assertRaisesRegex(TC.CamoPackageError, "Unsupported Kronos Camos extension"):
            TC.prepare_camo_package([bad], os.path.join(self.tmp, "bad"))

    def test_manifest_tampering_is_detected(self):
        src = self.rgb("skin.tga", 16, 16)
        pack = os.path.join(self.tmp, "pack")
        TC.prepare_camo_package([src], pack)
        with open(os.path.join(pack, "Camos", "skin.tga"), "ab") as fh:
            fh.write(b"changed")
        with self.assertRaisesRegex(TC.CamoPackageError, "integrity mismatch"):
            TC.validate_camo_package(pack)

    def test_install_plan_does_not_create_missing_camos_folder(self):
        src = self.rgb("skin.png", 16, 16)
        pack = os.path.join(self.tmp, "pack")
        TC.prepare_camo_package([src], pack)
        root = os.path.join(self.tmp, "kronos")
        os.makedirs(root)
        plan = TC.plan_camo_install(pack, root)
        self.assertFalse(plan["install_possible"])
        self.assertFalse(os.path.exists(os.path.join(root, "Assets", "Camos")))

    def test_install_backs_up_and_restore_recovers_original(self):
        src = self.rgb("skin.png", 16, 16)
        original = b"old-camo-content"
        root = os.path.join(self.tmp, "kronos")
        target = os.path.join(root, "Assets", "Camos")
        os.makedirs(target)
        with open(os.path.join(target, "skin.png"), "wb") as fh:
            fh.write(original)
        pack = os.path.join(self.tmp, "pack")
        TC.prepare_camo_package([src], pack)
        receipt = TC.install_camo_package(pack, root, game_running_check=lambda: False)
        self.assertTrue(os.path.isfile(receipt["receipt_path"]))
        with open(os.path.join(target, "skin.png"), "rb") as stream:
            self.assertNotEqual(stream.read(), original)
        restore = TC.restore_camo_install(receipt["receipt_path"], game_running_check=lambda: False)
        self.assertTrue(restore["complete"])
        with open(os.path.join(target, "skin.png"), "rb") as stream:
            self.assertEqual(stream.read(), original)

    def test_install_refuses_running_game_without_changes(self):
        src = self.rgb("skin.png", 16, 16)
        root = os.path.join(self.tmp, "kronos")
        target = os.path.join(root, "Assets", "Camos")
        os.makedirs(target)
        original = b"leave-me"
        with open(os.path.join(target, "skin.png"), "wb") as fh:
            fh.write(original)
        pack = os.path.join(self.tmp, "pack")
        TC.prepare_camo_package([src], pack)
        with self.assertRaisesRegex(TC.CamoPackageError, "BO7 is running"):
            TC.install_camo_package(pack, root, game_running_check=lambda: True)
        with open(os.path.join(target, "skin.png"), "rb") as stream:
            self.assertEqual(stream.read(), original)

    def test_restore_leaves_post_install_edit_untouched(self):
        src = self.rgb("skin.png", 16, 16)
        root = os.path.join(self.tmp, "kronos")
        target = os.path.join(root, "Assets", "Camos")
        os.makedirs(target)
        pack = os.path.join(self.tmp, "pack")
        TC.prepare_camo_package([src], pack)
        receipt = TC.install_camo_package(pack, root, game_running_check=lambda: False)
        changed = b"user changed this after installation"
        with open(os.path.join(target, "skin.png"), "wb") as fh:
            fh.write(changed)
        restore = TC.restore_camo_install(receipt["receipt_path"], game_running_check=lambda: False)
        self.assertFalse(restore["complete"])
        self.assertIn("skin.png", restore["conflicts_left_untouched"])
        with open(os.path.join(target, "skin.png"), "rb") as stream:
            self.assertEqual(stream.read(), changed)


class Maps(unittest.TestCase):
    def test_flip_and_renormalise(self):
        a = np.full((8, 8, 3), (128, 200, 230), np.uint8)
        f = np.asarray(TC.flip_green(Image.fromarray(a)))
        self.assertEqual(int(f[0, 0, 1]), 55)
        short = np.full((8, 8, 3), (160, 160, 200), np.uint8)   # length != 1
        n = TC.NF.decode_normals(np.asarray(TC.renormalise(Image.fromarray(short))))
        self.assertAlmostEqual(float(np.linalg.norm(n, axis=-1).mean()), 1.0, places=2)

    def test_normal_from_height_convention(self):
        y, x = np.mgrid[0:64, 0:64]
        bump = np.exp(-((x - 32) ** 2 + (y - 32) ** 2) / 60.0)
        gl = np.asarray(TC.normal_from_height(bump, 4, "gl")).astype(int)
        dx = np.asarray(TC.normal_from_height(bump, 4, "dx")).astype(int)
        # above the bump (smaller row) the surface faces up the image: GL green > 128, DX green < 128
        self.assertGreater(gl[26, 32, 1], 140)
        self.assertLess(dx[26, 32, 1], 116)
        self.assertGreater(gl[32, 38, 0], 140)   # right side faces right: red > 128

    def test_gloss_spec_ao(self):
        self.assertTrue(np.allclose(TC.roughness_to_gloss(np.array([0.0, 0.25, 1.0])), [1, 0.75, 0]))
        col = np.full((2, 2, 3), 0.8)
        dif, spec = TC.metal_to_spec(col, np.array([[0, 1], [0, 1]], float))
        self.assertAlmostEqual(dif[0, 1, 0], 0.0)
        self.assertAlmostEqual(spec[0, 0, 0], 0.04)
        self.assertAlmostEqual(spec[0, 1, 0], 0.8)
        h = np.zeros((32, 32))
        h[10:20, 10:20] = 1
        ao = TC.ao_from_height(h)
        self.assertLess(ao[9, 15], ao[15, 15] + 1e-9)
        self.assertTrue(np.allclose(TC.linear_to_srgb(TC.srgb_to_linear(np.linspace(0, 1, 11))), np.linspace(0, 1, 11)))

    def test_convention_guess(self):
        self.assertEqual(TC.guess_normal_convention("rock_normal_dx.png"), "dx")
        self.assertEqual(TC.guess_normal_convention("rock_nor_gl.png"), "gl")
        self.assertEqual(TC.guess_normal_convention("rock_n.png"), "unknown")
        self.assertEqual(TC.guess_normal_convention("rock_n.png", "fmodel"), "dx")


class Batch(Base):
    def test_bo3_process_and_gdt(self):
        self.rgb("Metal_Plate_albedo.png", 1000, 600)
        save(os.path.join(self.inp, "Metal_Plate_roughness.png"), self.rng.random((600, 1000)) * 255)
        a = np.zeros((64, 64, 4), np.uint8)
        a[..., :3] = 200
        a[..., 3] = 255
        a[:32, :, 3] = 0
        save(os.path.join(self.inp, "fence_c.png"), a, "RGBA")
        out = os.path.join(self.tmp, "out")
        r = TC.process([self.inp], out, {"target": "bo3", "prefix": "zm_t", "asset_folder": "zm_t",
                                         "gdt_name": "zm_t_tex"}, log=lambda m: None)
        self.assertEqual(r["errors"], [])
        names = sorted(os.listdir(out))
        for n in ("zm_t_metal_plate_c.png", "zm_t_metal_plate_n.png", "zm_t_metal_plate_g.png", "zm_t_fence_c.png",
                  "zm_t_tex.gdt", "texture_tool_report.json"):
            self.assertIn(n, names)
        self.assertEqual(image_size(os.path.join(out, "zm_t_metal_plate_c.png")), (1024, 512))
        ents = {e["name"]: e for e in CHK.parse_gdt(r["gdt"])}
        self.assertEqual(ents["i_zm_t_metal_plate_n"]["keys"]["semantic"], "normalMap")
        self.assertEqual(ents["i_zm_t_metal_plate_c"]["keys"]["compressionmethod"], "compressed no alpha")
        self.assertEqual(ents["i_zm_t_metal_plate_c"]["keys"]["baseimage"],
                         "texture_assets\\zm_t\\zm_t_metal_plate_c.png")
        mat = ents["zm_t_metal_plate"]["keys"]
        self.assertEqual(mat["materialtype"], "lit")
        self.assertEqual(mat["colormap"], "i_zm_t_metal_plate_c")
        self.assertEqual(mat["normalmap"], "i_zm_t_metal_plate_n")
        self.assertEqual(mat["cosinepowermap"], "i_zm_t_metal_plate_g")
        self.assertEqual(ents["zm_t_fence"]["keys"]["materialtype"], "lit_alphatest")
        self.assertEqual(ents["i_zm_t_fence_c"]["keys"]["compressionmethod"], "compressed")
        text = read_text(r["gdt"])
        self.assertIn('"mipBase" "1/1"', text)            # 10-17 lesson: never half size
        # bo3_map_checker intentionally filters non-reference GDT keys, so
        # assert the alpha shader flag in the generated source text itself.
        self.assertIn('"alphaTexture" "1"', text)
        self.assertIn('"surfaceType" "metal"', text)
        self.assertNotIn("__NAME__", text)
        gl = image_array(os.path.join(out, "zm_t_metal_plate_g.png"), "L").astype(float)
        self.assertGreater(gl.std(), 10)                  # real gloss from roughness, not flat

    def test_alpha_flag_is_preserved_for_transparent_and_emissive_materials(self):
        rgba = np.zeros((64, 64, 4), np.uint8)
        rgba[..., :3] = (180, 80, 30)
        rgba[..., 3] = 255
        rgba[:32, :, 3] = 0
        save(os.path.join(self.inp, "window_c.png"), rgba, "RGBA")
        save(os.path.join(self.inp, "window_e.png"), rgba, "RGBA")

        out = os.path.join(self.tmp, "alpha_flags")
        result = TC.process([self.inp], out, {"target": "bo3", "generate_normal": False}, log=lambda _m: None)
        self.assertEqual(result["errors"], [])
        entries = {e["name"]: e for e in CHK.parse_gdt(result["gdt"])}

        # Cutout keeps the material type and its image alpha enabled.
        fence = entries["window"]["keys"]
        self.assertEqual(fence["materialtype"], "lit_emissive")
        gdt_text = read_text(result["gdt"])
        self.assertIn('"alphaTexture" "1"', gdt_text)
        self.assertIn('"colorMap00" "i_window_e"', gdt_text)

        # Explicit blend mode also keeps the independently-authored alpha flag.
        blend = TC.process_set(
            {"name": "glass", "maps": {"colour": os.path.join(self.inp, "window_c.png")}},
            os.path.join(self.tmp, "blend"),
            {"target": "bo3", "generate_normal": False, "material_type": "lit_transparent"},
            log=lambda _m: None,
        )
        blend_gdt = TC.bo3_entries([blend], "alpha_flags")
        self.assertIn('"materialType" "lit_transparent"', blend_gdt)
        self.assertIn('"alphaTexture" "1"', blend_gdt)

    def test_waw_packing(self):
        self.rgb("rock_c.png", 4096, 4096)
        out = os.path.join(self.tmp, "waw")
        r = TC.process([self.inp], out, {"target": "waw", "max_side": 1024}, log=lambda m: None)
        with Image.open(os.path.join(out, "rock_s.tga")) as spec:
            self.assertEqual(spec.mode, "RGBA")
            self.assertEqual(spec.size, (1024, 1024))
        text = read_text(r["gdt"])
        self.assertIn('"materialType" "world phong"', text)
        self.assertIn("rock_c.tga", text)
        self.assertIn('"specColorMap" "texture_assets\\\\blackwing\\\\rock_s.tga"', text)

    def test_bo7_ui_only(self):
        self.rgb("icon_c.png", 300, 150)
        self.rgb("icon_n.png", 300, 150)
        out = os.path.join(self.tmp, "bo7")
        r = TC.process([self.inp], out, {"target": "bo7"}, log=lambda m: None)
        self.assertIsNone(r["gdt"])
        self.assertEqual(sorted(f for f in os.listdir(out) if f.endswith(".png")), ["icon.png"])
        self.assertTrue(any("2D UI images only" in n for n in r["results"][0]["notes"]))

    def test_bo3_ui_material(self):
        self.rgb("hud_star.png", 100, 100)
        out = os.path.join(self.tmp, "ui")
        r = TC.process([self.inp], out, {"target": "bo3", "ui": True}, log=lambda m: None)
        ents = {e["name"]: e for e in CHK.parse_gdt(r["gdt"])}
        self.assertEqual(ents["hud_star"]["keys"]["materialtype"], "2d_blend")
        self.assertEqual(ents["i_hud_star"]["keys"]["semantic"], "2d")

    def test_never_overwrite_original(self):
        src = self.rgb("wall_c.png", 64, 64)
        before = read_bytes(src)
        r = TC.process([self.inp], self.inp, {"target": "bo3", "generate_normal": False}, log=lambda m: None)
        self.assertTrue(r["errors"] and "refusing to overwrite" in r["errors"][0]["error"])
        self.assertEqual(read_bytes(src), before)

    def test_replace_makes_backup(self):
        src = self.rgb("wall_c.png", 100, 60)
        before = read_bytes(src)
        r = TC.process([self.inp], None, {"target": "bo3"}, mode="replace", log=lambda m: None)
        self.assertTrue(os.path.isdir(r["backup"]))
        self.assertEqual(read_bytes(os.path.join(r["backup"], "wall_c.png")), before)
        self.assertEqual(image_size(src), (128, 64))

    def test_library_manifest(self):
        self.rgb("brick_c.png", 64, 64)
        lib = os.path.join(self.tmp, "lib")
        hf = os.path.join(self.tmp, "hashes.json")
        r = TC.process([self.inp], None, {"target": "bo3", "gdt_name": "bricks"}, mode="library",
                       meta={"source": "polyhaven", "licence": "CC0"}, lib_root=lib, log=lambda m: None,
                       hash_file=hf)
        with open(r["manifest"], encoding="utf-8") as stream:
            man = json.load(stream)
        self.assertEqual(man["format"], TC.HUB.MANIFEST_FORMAT)
        self.assertEqual(man["licence"]["id"], "CC0")
        self.assertTrue(any(o["file"].endswith("brick_c.png") for o in man["outputs"]))
        self.assertTrue(os.path.isfile(os.path.join(lib, "CREDITS.txt")))
        self.assertTrue(os.path.isfile(hf))

    def test_checks(self):
        self.rgb("a_c.png", 100, 60)
        self.rgb("a_n.png", 100, 60)                  # random noise: not normal-like
        self.rgb("b_normal.png", 64, 64)              # no colour map
        self.rgb("A-c.png", 64, 64)                   # not a duplicate (different base)
        f = TC.check(TC.scan([self.inp]), "bo3")
        msgs = " | ".join(x["msg"] for x in f)
        self.assertIn("not a power of two", msgs)
        self.assertIn("no colour map", msgs)
        self.assertIn("does not look like a tangent-space normal map", msgs)
        big = save(os.path.join(self.inp, "huge_c.png"), np.zeros((16, 4100, 3)))
        f = TC.check([big], "waw")
        self.assertTrue(any(x["level"] == "red" and "limit" in x["msg"] for x in f))

    def test_duplicate_names(self):
        sub = os.path.join(self.inp, "x")
        os.makedirs(sub)
        self.rgb("Crate_c.png")
        save(os.path.join(sub, "crate_albedo.png"), np.zeros((8, 8, 3)))
        f = TC.check(TC.scan([self.inp]), "bo3")
        self.assertTrue(any("second colour map" in x["msg"] for x in f))

    def test_flip_dx_to_gl(self):
        self.rgb("p_c.png", 32, 32)
        save(os.path.join(self.inp, "p_normal_dx.png"), np.full((32, 32, 3), (128, 60, 240)))
        out = os.path.join(self.tmp, "flip")
        r = TC.process([self.inp], out, {"target": "bo3"}, log=lambda m: None)
        n = image_array(os.path.join(out, "p_n.png"))
        self.assertGreater(int(n[0, 0, 1]), 128)
        self.assertTrue(any("flipped DX -> GL" in x for x in r["results"][0]["notes"]))


class Window(unittest.TestCase):
    def test_imports(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("texture_tool_win", os.path.join(TOOLS, "texture_tool.pyw"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertTrue(hasattr(mod, "App"))

    def test_registry(self):
        with open(os.path.join(TOOLS, "registry", "texture_tool.json"), encoding="utf-8") as stream:
            d = json.load(stream)
        self.assertEqual(d["exe_name"], "Blackwing Texture Tool")
        self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(TOOLS), d["icon"])))
        self.assertTrue(os.path.isfile(TC.TEMPLATE_FILE))
        self.assertEqual(sorted(TC.load_templates()), ["2d", "img", "img2d", "lit"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
