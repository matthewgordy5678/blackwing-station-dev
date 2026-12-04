"""Tests for the Muse 3D model / converter merge (12-01, batch e1), against the CURRENT tools.

    py -3.12 -m unittest tests.test_muse_3d_merge_e1 -v          (from tools)

Covers the companion modules (lod0_dedup, winding check, material_scalars, normal_fidelity, cast_colour,
texture_pow2_mips, model_bundle_deep_check, bo3_gdt_textures slots, prop_match normal maps) and one end-to-end
model_convert run on a tiny synthetic bundle in a temp folder. Offline; never touches the game.
"""
import json
import os
import shutil
import struct
import sys
import tempfile
import unittest
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import numpy as np  # noqa: E402

import bo3_gdt_textures as gdt  # noqa: E402
import cast_colour  # noqa: E402
import lod0_dedup  # noqa: E402
import material_scalars  # noqa: E402
import model_bundle_deep_check as deep  # noqa: E402
import model_convert as mc  # noqa: E402
import normal_fidelity  # noqa: E402
import texture_pow2_mips as tpm  # noqa: E402


class Tmp(unittest.TestCase):
    def setUp(self):
        warnings.simplefilter("ignore", ResourceWarning)
        self.tmp = tempfile.mkdtemp(prefix="bw_muse_e1_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)


class Lod0Dedup(unittest.TestCase):
    def test_drops_degenerate_and_duplicates(self):
        pos = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0], [20, 0, 0]], float)
        uv = np.zeros((4, 2)); nrm = np.tile([0, 0, 1.0], (4, 1))
        idx = np.array([[0, 1, 2], [0, 2, 1], [0, 1, 3], [0, 1, 2]])  # reversed dup, collinear, exact dup
        p, u, n, i, rep = lod0_dedup.clean_surface(pos, uv, nrm, idx)
        self.assertEqual((rep["degenerate"], rep["duplicate"], rep["dropped"]), (1, 2, 3))
        self.assertEqual(len(i), 1)
        self.assertEqual(len(p), 3)  # unused vertex pruned
        self.assertLess(i.max(), len(p))


class Winding(unittest.TestCase):
    def test_summary_verdicts(self):
        pos = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], float)
        idx = np.array([[0, 1, 2]])
        up = np.tile([0, 0, 1.0], (3, 1))
        self.assertEqual(mc._winding_summary(pos, up, idx)["verdict"], "consistent")
        self.assertEqual(mc._winding_summary(pos, -up, idx)["verdict"], "inverted")
        self.assertEqual(mc._winding_summary(pos, up * 0, idx)["verdict"], "no_normals")


class Scalars(Tmp):
    def test_parse_and_enrich(self):
        sc = material_scalars.mtl_scalars(["Kd 0.8 0.1 0.1", "Ns 200", "d 0.6", "illum 2"])
        self.assertEqual(sc["diffuse"], [0.8, 0.1, 0.1])
        row = {"name": "brick", "textures": {"colour": None, "nog": None}, "notes": [], "alpha": "opaque"}
        material_scalars.enrich_material_row(row, sc, self.tmp, self.tmp)
        self.assertEqual(row["base_colour"], [204, 26, 26])
        self.assertEqual(row["alpha_mode"], "blend")
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, os.path.basename(row["textures"]["colour"]["png"]))))
        self.assertTrue(cast_colour.decide_colour(row)["present"])

    def test_placeholder_white_is_not_a_colour(self):
        row = {"name": "stock", "textures": {"colour": None, "nog": None}, "notes": [], "alpha": "opaque"}
        material_scalars.enrich_material_row(row, material_scalars.mtl_scalars(["Kd 1.0 1.0 1.0"]), self.tmp, self.tmp)
        self.assertNotIn("base_colour", row)
        self.assertIsNone(row["textures"]["colour"])
        self.assertFalse(cast_colour.decide_colour(row)["present"])


class NormalFidelity(Tmp):
    def test_renormalised_nog(self):
        from PIL import Image
        rng = np.random.default_rng(1)
        v = rng.normal(size=(64, 64, 3)); v[..., 2] = np.abs(v[..., 2]) + 0.2
        v /= np.linalg.norm(v, axis=2, keepdims=True)
        p = os.path.join(self.tmp, "n.png")
        Image.fromarray(normal_fidelity.encode_normals(v), "RGB").save(p)
        arr, rep = normal_fidelity.build_nog(p, (16, 16))
        nx = arr[:, :, 3] / 255.0 * 2 - 1; ny = arr[:, :, 1] / 255.0 * 2 - 1
        self.assertTrue(rep["renormalized"])
        self.assertLessEqual(float((nx ** 2 + ny ** 2).max()), 1.02)
        self.assertGreater(rep["legacy_vs_renorm_deg"]["mean_deg"], 1.0)


class Pow2(unittest.TestCase):
    def test_sizes(self):
        self.assertEqual(tpm.pow2_size(1920, 1000, "floor")[0], (1024, 512))
        self.assertEqual(tpm.pow2_size(1920, 1000, "nearest")[0], (2048, 1024))
        self.assertEqual(mc.pow2_nearest(700), 512)


class DeepCheck(Tmp):
    def test_format_family_and_dds_header(self):
        self.assertEqual(deep._fmt_family("uncompressed A8R8G8B8"), deep._fmt_family("uncompressed"))
        self.assertEqual(deep._fmt_family("BC7_UNORM_SRGB (DX10 99)"), "BC7")
        self.assertNotEqual(deep._fmt_family("BC1/DXT1"), deep._fmt_family("uncompressed"))
        p = os.path.join(self.tmp, "x.dds")
        head = bytearray(128); head[:4] = b"DDS "
        struct.pack_into("<IIII", head, 4, 124, 0, 8, 16); head[84:88] = b"DXT1"
        open(p, "wb").write(bytes(head))
        self.assertEqual(deep.dds_info(p)["format"], "BC1/DXT1")


class GdtSlots(Tmp):
    def test_colour_only_without_field_map(self):
        root = os.path.join(self.tmp, "bo3"); os.makedirs(os.path.join(root, "texture_assets"))
        os.makedirs(os.path.join(root, "images"))
        open(os.path.join(root, "images", "w_c.tif"), "wb").write(b"x")
        open(os.path.join(root, "images", "w_n.tif"), "wb").write(b"x")
        open(os.path.join(root, "texture_assets", "a.gdt"), "w").write(
            '{\n\t"wood" ( "material.gdf" )\n\t{\n\t\t"colorMap" "i_wood_c"\n\t\t"normalMap" "i_wood_n"\n\t}\n'
            '\t"i_wood_c" ( "image.gdf" )\n\t{\n\t\t"baseImage" "images\\\\w_c.tif"\n\t}\n'
            '\t"i_wood_n" ( "image.gdf" )\n\t{\n\t\t"baseImage" "images\\\\w_n.tif"\n\t}\n}\n')
        res, rep = gdt.resolve_slots(root, ["wood"])          # 12-02: normalMap is a confirmed field now
        self.assertEqual(sorted(res.get("wood", {})), ["colour", "normal"])
        self.assertEqual(rep["slot_status"]["normal"], "confirmed")
        res2, _ = gdt.resolve_slots(root, ["wood"], {"colour": "colorMap", "normal": "normalMap"})
        self.assertEqual(sorted(res2["wood"]), ["colour", "normal"])
        self.assertEqual(gdt.resolve_colours(root, ["wood"])["wood"], res["wood"]["colour"])


class PropMatchNormals(Tmp):
    def test_read_obj_normal_tex(self):
        import prop_match
        open(os.path.join(self.tmp, "m.mtl"), "w").write("newmtl a\nmap_Kd a_c.png\nmap_Bump a_n.png\n")
        open(os.path.join(self.tmp, "m.obj"), "w").write(
            "mtllib m.mtl\nv 0 0 0\nv 1 0 0\nv 0 1 0\nvt 0 0\nvt 1 0\nvt 0 1\nusemtl a\nf 1/1 2/2 3/3\n")
        meshes = prop_match.read_obj(os.path.join(self.tmp, "m.obj"))
        self.assertTrue(meshes and meshes[0]["normal_tex"].endswith("a_n.png"))


class ConvertEndToEnd(Tmp):
    def _bundle(self):
        b = os.path.join(self.tmp, "vb"); rd = os.path.join(b, "rooms", "r1"); os.makedirs(rd)
        os.makedirs(os.path.join(b, "textures"))
        lines = []
        n = 6
        for j in range(n + 1):
            for i in range(n + 1):
                lines.append("v %d %d 0" % (i * 16, j * 16))
                lines.append("vt %.4f %.4f" % (i / n, j / n))
        lines.append("vn 0 0 1")
        lines.append("usemtl red")
        for j in range(n):
            for i in range(n):
                a = j * (n + 1) + i + 1; bb = a + 1; c = a + n + 1; d = c + 1
                lines.append("f %d/%d/1 %d/%d/1 %d/%d/1" % (a, a, bb, bb, d, d))
                lines.append("f %d/%d/1 %d/%d/1 %d/%d/1" % (a, a, d, d, c, c))
        lines.append("f 1/1/1 2/2/1 3/3/1")  # collinear: degenerate
        lines.append("f 1/1/1 2/2/1 1/1/1")  # repeated vertex: degenerate
        lines.append("f 1/1/1 2/2/1 %d/%d/1" % (n + 3, n + 3))  # exact duplicate of the first grid triangle
        open(os.path.join(rd, "r1.obj"), "w").write("\n".join(lines) + "\n")
        open(os.path.join(rd, "r1.mtl"), "w").write("newmtl red\nKd 0.8 0.1 0.1\nNs 200\nd 1.0\n")
        man = {"project": "t", "rooms": [{"room": "r1", "mesh": {"file": "rooms/r1/r1.obj", "mtl": "rooms/r1/r1.mtl"},
                                          "materials": [{"name": "red", "textures": {}, "colour_map": None,
                                                         "normal_map": None, "notes": []}],
                                          "transform": {"from": "test"}}]}
        json.dump(man, open(os.path.join(b, "manifest.json"), "w"))
        return b

    def test_convert_cleans_lod0_and_records_new_fields(self):
        b = self._bundle(); out = os.path.join(self.tmp, "bw")
        logs = []
        mc.convert(b, lods=[1.0, 0.5], dds=False, cast=True, out=out, log=logs.append)
        mesh = json.load(open(os.path.join(out, "r1", "mesh.json")))
        self.assertEqual((mesh["lod0_dedup"]["degenerate"], mesh["lod0_dedup"]["duplicate"]), (2, 1))
        self.assertEqual(mesh["lods"][0]["surfaces"][0]["winding"]["verdict"], "consistent")
        self.assertIn("source_obj_audit", mesh)
        mat = json.load(open(os.path.join(out, "r1", "material.json")))["materials"][0]
        self.assertEqual(mat["base_colour"], [204, 26, 26])
        self.assertTrue(mat["textures"]["nog"]["renormalized"])
        self.assertTrue(mat["cast_c0"]["c0"])
        idx = json.load(open(os.path.join(out, "index.json")))
        self.assertEqual(idx["pow2_mode"], "floor")
        rep = deep.check_dir(out)
        self.assertFalse([m for m in rep["bad"] if "LOD0" in m], rep["bad"])
        self.assertTrue(any("LOD0 dropped 3 (2 degenerate, 1 duplicate)" in line for line in logs), logs)


if __name__ == "__main__":
    unittest.main()
