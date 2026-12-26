"""Original offline fixtures for automatic export conversion."""
import json
import shutil
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import bw_auto_port as auto
import bw_asset_bundle as bundles


class AutoPort(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.out = self.base / "converted"

    def test_clip(self):
        from cast_reader import C
        clip = C.Cast()
        a = clip.CreateRoot().CreateAnimation()
        a.SetFramerate(30)
        curve = a.CreateCurve()
        curve.SetNodeName("root")
        curve.SetKeyPropertyName("tx")
        curve.SetKeyFrameBuffer([0, 4])
        curve.SetFloatKeyValueBuffer([0, 1])
        src = self.base / "test.cast"
        clip.save(str(src))
        target, warnings = auto.convert_one("animations", src, self.out, "slide", "sample")
        self.assertTrue(warnings)
        self.assertEqual(target.read_bytes()[:6], b"SEAnim")

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg unavailable")
    def test_audio(self):
        src = self.base / "sample.wav"
        with wave.open(str(src), "wb") as w:
            w.setparams((1, 2, 22050, 0, "NONE", ""))
            w.writeframes(bytes(4410))
        target, _ = auto.convert_one("sounds", src, self.out, "sample", "sample")
        with wave.open(str(target)) as result:
            self.assertEqual((result.getframerate(), result.getnchannels()), (48000, 2))

    def test_take_everything_resumes(self):
        import runpy
        from unittest.mock import patch
        module = runpy.run_path(str(ROOT / "tools/bw_take_all.pyw"))
        t = module["Taker"](dict(id="sample", name="Sample", what=[], reader="own"), self.base)
        home = t.out / "sample" / "icon"
        (home / "pictures").mkdir(parents=True)
        (home / "export_report.json").write_text(json.dumps(
            dict(what="hud", thing="icon", game="sample", game_packs_unchanged=True)))
        Image.new("RGBA", (4, 4)).save(home / "pictures/icon.png")
        with patch.object(t, "wait_for_room", return_value=True):
            for _ in range(2):
                self.assertIn("0 conversion batches", t.take())
        self.assertEqual(len(list(t.out.glob("_converted/*/run_*/*.png"))), 1)

    def test_library_and_repair(self):
        import runpy
        import os
        from unittest.mock import patch
        import bw_conversion_library as library
        mod = runpy.run_path(str(ROOT / "tools/bw_take_all.pyw"))
        t = mod["Taker"](dict(id="sample", name="Sample", what=["hud","weapons"], reader="own"), self.base)
        home = t.out / "sample" / "icon"
        (home / "pictures").mkdir(parents=True)
        (home / "export_report.json").write_text(json.dumps(
            dict(what="hud", thing="icon", game="sample", game_packs_unchanged=True)))
        source = home / "pictures/icon.tga"
        Image.new("RGBA", (4, 4)).save(source)
        with patch.object(t, "wait_for_room", return_value=True):
            t.take(resume=True)
            rows = library.read(t.out)
            first = list(library.visible(rows, "ICON hud", "Converted"))[0]
            self.assertTrue(library.folder(t.out, first).is_dir())
            self.assertFalse(list(library.visible(rows, state="Failed")))
            t.take(resume=True)
            self.assertIn("1 reused", t.stats)
            old = source.stat()
            Image.new("RGBA", (4, 4), (1, 2, 3, 4)).save(source)
            self.assertEqual(old.st_size, source.stat().st_size)
            os.utime(source, (old.st_atime, old.st_mtime + 10))
            t.take(resume=True)
            self.assertIn("0 reused", t.stats)
            current = next(iter(library.read(t.out).values()))
            self.assertNotEqual(first["output"], current["output"])
            (library.folder(t.out, current) / "conversion.json").rename(t.out / "saved.json")
            t.take(resume=True)
            self.assertIn("0 reused", t.stats)
            source.write_bytes(b"invalid")
            t.take(resume=True)
            self.assertEqual(len(list(library.visible(library.read(t.out), state="Failed"))), 1)
            with self.assertRaises(ValueError):
                library.folder(t.out, {"source":"../../private"})
            with patch.object(t, "run", return_value=(1, ["ERROR failed"])) as run:
                result = t.take({"weapons"})
                self.assertIn("1 export failures", result)
                self.assertEqual(run.call_count, 1)

    def test_auto_batch(self):
        for kind in ("pictures", "hud"):
            batch = bundles.reserve(self.base, {})
            home = batch / "sample" / "test"
            (home / "pictures").mkdir(parents=True)
            (home / "export_report.json").write_text(json.dumps(dict(
                what=kind, thing="test", game="sample", game_packs_unchanged=True)))
            source = home / "pictures" / "icon.tga"
            Image.new("RGBA", (8, 8), (10, 20, 30, 40)).save(source)
            bundles.finish(batch, "sample", kind, 1)
            auto.run(batch)
            files, errors = bundles.collect(batch)
            self.assertFalse(errors)
            target = next(p for p, _ in files if p.suffix == ".png")
            with Image.open(target) as im:
                self.assertEqual(im.getpixel((0, 0)), (10, 20, 30, 40))
            target.write_bytes(b"partial")
            self.assertTrue(bundles.collect(batch)[1])


if __name__ == "__main__":
    unittest.main()
