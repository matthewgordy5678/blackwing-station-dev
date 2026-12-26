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

    def test_batch(self):
        report = self.base / "conversion.json"
        report.write_text('{"results":[{"output":"model/view.cast"},{"error":"missing"}]}')
        self.assertEqual(preview.choices(self.base, report), [self.part])


if __name__ == "__main__":
    unittest.main()
