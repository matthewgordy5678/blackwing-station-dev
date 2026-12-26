import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bw_converted_preview as preview


class ConvertedPreview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.part = self.base / "model" / "view.cast"
        self.part.parent.mkdir()
        self.part.touch()

    def test_relative_material_and_render(self):
        mesh = dict(material="paint", material_slots={"albedo":"../paint.png", "normal":"../gone.dds"},
                    positions=[(0,0,0),(90,0,0),(0,90,0)], indices=[0,1,2], uvs=[(0,0),(1,0),(0,1)])
        Image.new("RGB", (2,2), "green").save(self.base / "paint.png")
        with patch("cast_reader.read_model", return_value={"meshes":[mesh]}):
            model, info, notes = preview.mesh(self.part, self.base)
            self.assertEqual(notes, ["paint: missing normal"])
            self.assertIn("sampled textures", info)
            camera = preview.core.Camera()
            camera.frame(model.bounds())
            _, count = preview.core.render(preview.core.Scene(model), camera, 240, 180)
            self.assertEqual(count, 1)
            mesh["indices"] = [0,2,9]
            with self.assertRaisesRegex(ValueError, "index"):
                preview.mesh(self.part, self.base)

    def test_outside_path(self):
        base = self.part.parent
        outside = self.base / "outside.png"
        outside.touch()
        with self.assertRaises(ValueError):
            preview.local(base, base / "../outside.png")

    def test_waveform(self):
        path = self.base / "test.wav"
        with wave.open(str(path), "wb") as w:
            w.setparams((1,2,8000,0,"NONE",""))
            w.writeframes(bytes(1600))
        image, info = preview.flat(path)
        self.assertEqual(image.width, 960)
        self.assertIn("0.10 s", info)

    def test_map_axes_texture_and_markers(self):
        import json
        import numpy as np
        home = self.base / "map"
        path = home / "geometry/scene.glb"
        path.parent.mkdir(parents=True)
        path.touch()
        Image.new("RGBA", (4, 4), (255, 0, 0, 255)).save(home / "ground.png")
        (home / "entities.json").write_text(json.dumps({"entities":[dict(role="door",origin=[3,4,5])]}))
        doc = dict(asset=dict(generator="Blackwing mp_source"), images=[dict(uri="../ground.png")],
                   textures=[dict(source=0)], materials=[dict(name="Ground",pbrMetallicRoughness={
                       "baseColorTexture":{"index":0}}), dict(name="bw_clip_player")])
        parts = [(0, np.array([[0,0,0],[2,0,0],[0,0,1]]) * preview.core.GLB_TO_INCH,
                  [[0,0],[1,0],[0,1]], [[0,1,2]])]
        with patch.object(preview.core, "glb_surfaces", return_value=(parts, doc, b"")):
            model, _, notes = preview.mesh(path, self.base)
            self.assertFalse(notes)
            self.assertEqual(model.meta["points"]["door"], [[3,4,5]])
            self.assertEqual(model.meta["collision"], ["1"])
            np.testing.assert_allclose(model.bounds()[1], [2,1,0])
            self.assertEqual(model.materials["0"]["image"].getpixel((0,0)), (255,0,0,255))
            doc["images"][0]["uri"] = "../../../outside.dds"
            self.assertIn("Ground: missing or unreadable albedo", preview.mesh(path, self.base)[2])

    def test_depth_and_cancel(self):
        import numpy as np
        model = preview.core.Model("preview", "", "test")
        model.lods = [[]]
        for name, z, color in (("near", 5, "red"), ("far", 0, "blue")):
            model.materials[name] = {"image": Image.new("RGBA", (4,4), color)}
            model.lods[0].append(preview.core.Surface(name, [[-40,-40,z],[40,-40,z],[0,40,z]],
                                                       [[0,0],[1,0],[.5,1]], [[0,1,2]]))
        camera = preview.core.Camera()
        camera.pitch, camera.dist = 89.99, 100
        raster = preview.materials.raster
        red = raster(model, camera, 100, 100).getpixel((50,50))
        blue = raster(model, camera, 100, 100, ["near"]).getpixel((50,50))
        self.assertGreater(red[0], red[2])
        self.assertGreater(blue[2], blue[0])
        self.assertIsNone(raster(model, camera, 100, 100, cancelled=lambda: True))

    def test_batch(self):
        report = self.base / "conversion.json"
        report.write_text('{"results":[{"output":"model/view.cast"},{"error":"missing"}]}')
        self.assertEqual(preview.choices(self.base, report), [self.part])


if __name__ == "__main__":
    unittest.main()
