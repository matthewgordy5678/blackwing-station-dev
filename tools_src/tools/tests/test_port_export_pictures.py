"""Model pictures of real-shaped exports (12-26): Greyhound / Blackwing export glbs link DDS files through
MSFT_texture_dds and keep them in ../textures/dds. Offline, temp folders only."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
from PIL import Image  # noqa: E402
from bw_port import assets, model  # noqa: E402


def gltf(uri):
    return {"asset": {"generator": "Greyhound", "version": "2.0"}, "extensionsUsed": ["MSFT_texture_dds"],
            "images": [{"uri": uri, "mimeType": "image/vnd-ms.dds"}],
            "textures": [{"extensions": {"MSFT_texture_dds": {"source": 0}}}],
            "materials": [{"name": "gun", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}]}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.export = self.base / "t6_gun"
        (self.export / "geometry").mkdir(parents=True)
        (self.export / "textures" / "dds").mkdir(parents=True)
        (self.export / "export_report.json").write_text("{}", encoding="utf-8")
        self.pic = self.export / "textures" / "dds" / "gun_c.dds"
        self.pic.write_bytes(b"DDS stand-in bytes")
        (self.base / "secret.dds").write_bytes(b"not part of the export")
        self.glb = self.export / "geometry" / "gun.glb"
        self.work = self.base / "work"

    def albedo(self, uri, glb=None):
        flags = []
        mats = model._materials(gltf(uri), [b""], str(glb or self.glb), str(self.work), flags, ["gun"])
        return mats["gun"]["albedo"], [f["code"] for f in flags]


class ExportPictures(Base):
    def test_dds_link_in_the_export_is_used(self):
        got, codes = self.albedo("../textures/dds/gun_c.dds")
        self.assertEqual(os.path.normcase(got), os.path.normcase(os.path.realpath(self.pic)))
        self.assertEqual(codes, [])

    def test_outside_the_export_is_still_refused(self):
        got, codes = self.albedo("../../secret.dds")
        self.assertIsNone(got)
        self.assertEqual(codes, ["picture_outside"])
        got, codes = self.albedo(str(self.base / "secret.dds"))
        self.assertIsNone(got)

    def test_without_an_export_report_only_the_own_folder(self):
        (self.export / "export_report.json").unlink()
        got, codes = self.albedo("../textures/dds/gun_c.dds")
        self.assertIsNone(got)
        self.assertEqual(codes, ["picture_outside"])

    def test_missing_picture_is_named(self):
        got, codes = self.albedo("../textures/dds/gone.dds")
        self.assertIsNone(got)
        self.assertEqual(codes, ["picture_missing"])


class ListPictures(Base):
    """bump, shine and metal colour stand only in the export's materials.json"""
    def put(self, name, colour, size=(8, 8)):
        Image.new("RGBA", size, colour).save(self.export / "textures" / "dds" / name)
        return "textures/dds/" + name

    def read(self, game="bo2", schema="blackwing.materials/1", **channels):
        self.put("gun_c.png", (10, 10, 10, 255))
        (self.export / "materials.json").write_text(json.dumps(
            {"schema": schema, "game": game, "materials": {"gun": {"channels": channels}}}), encoding="utf-8")
        flags = []
        m = model._materials(gltf("../textures/dds/gun_c.png"), [b""], str(self.glb), str(self.work), flags, ["gun"])["gun"]
        return m, [f["code"] for f in flags]

    def shine(self, colour, **more):
        t = self.put("gun_s.png", colour)
        return {"roughness": {"texture": t, "channel": "a", **more}, "specular": {"texture": t}}

    def test_bump_and_shine_come_from_the_list(self):
        m, codes = self.read(normal={"texture": self.put("gun_n.png", (128, 128, 0, 255))}, **self.shine((180, 180, 180, 90), invert=True))
        self.assertEqual([os.path.basename(m[k]) for k in ("albedo", "normal", "specgloss")], ["gun_c.png", "gun_n.png", "gun_s.png"])
        self.assertEqual(codes, [])

    def test_black_ops_1_shine_is_bright_too(self):
        m, _ = self.read("bo1", **self.shine((180, 180, 180, 90)))
        self.assertEqual(os.path.basename(m["specgloss"]), "gun_s.png")

    def test_a_real_roughness_picture_is_turned_round(self):
        m, _ = self.read("other", **self.shine((180, 170, 160, 90)))
        with Image.open(m["specgloss"]) as im:
            self.assertEqual(im.getpixel((0, 0)), (180, 170, 160, 165))
        m, _ = self.read("other", roughness={"texture": self.put("r.png", (200, 0, 0, 255)), "channel": "r"})
        with Image.open(m["gloss"]) as im:
            self.assertEqual(im.getpixel((0, 0)), 55)

    def test_three_masks_in_one_picture_are_no_colour(self):
        c = self.shine((255, 70, 0, 90))
        c["specular"]["source_image"] = "~$white-r&flamer_ao-r&$black-~4fc9b4fc.dds"
        m, codes = self.read("bo1", **c)
        self.assertEqual(codes, [])
        self.assertIsNone(m["specgloss"])
        for k, v in (("gloss", 90), ("occlusion", 70)):
            with Image.open(m[k]) as im:
                self.assertEqual(im.getpixel((0, 0)), v)
        c["specular"]["source_image"] = "~~-ggalil_sc-rgb&~-rgalil~e2bd12c5.dds"
        self.assertTrue(self.read("bo1", **c)[0]["specgloss"])

    def test_a_list_can_not_reach_outside(self):
        for bad in ("../secret.dds", str(self.base / "secret.dds")):
            m, codes = self.read(normal={"texture": bad})
            self.assertIsNone(m["normal"])
            self.assertEqual(codes, ["picture_outside"])

    def test_another_list_or_a_broken_one_changes_nothing(self):
        self.assertIsNone(self.read(schema="else/1", normal={"texture": self.put("gun_n.png", (1, 2, 3, 255))})[0]["normal"])
        (self.export / "materials.json").write_text("{", encoding="utf-8")
        self.assertTrue(self.albedo("../textures/dds/gun_c.dds")[0])

    def test_metal_gets_its_colour_and_plastic_stays(self):
        for shine, seen in (((180, 120, 60, 90), True), ((50, 50, 50, 90), False)):
            m, _ = self.read(**self.shine(shine, invert=True))
            q = assets.pbr_pictures("gun", m, str(self.work / "slots"))
            with Image.open(q["colormap"][1]) as im:
                r, g, b, a = im.convert("RGBA").getpixel((0, 0))
            self.assertEqual(a, 255)
            if seen:
                self.assertTrue(r > 150 and r > g > b, (r, g, b))
            else:
                self.assertEqual((r, g, b), (10, 10, 10))
            self.assertEqual(os.path.basename(q["specularmap"][1]), "gun_s.png")


if __name__ == "__main__":
    unittest.main()
