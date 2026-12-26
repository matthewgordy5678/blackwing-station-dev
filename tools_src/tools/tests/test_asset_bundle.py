import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import bw_asset_bundle as B
import bw_launcher_handoff as H


class BundleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.client = self.base / "client"
        self.client.mkdir()

    def item(self, batch, kind, name):
        folder = batch / "sample" / name
        rel = {"hud":"pictures/icon.png", "pictures":"pictures/image.png", "sounds":"sounds/clip.wav",
               "animations":"animations/walk.cast"}.get(kind, "geometry/model.glb")
        path = folder / rel
        path.parent.mkdir(parents=True)
        path.write_bytes(b"fixture")
        (folder / "export_report.json").write_text(json.dumps(dict(thing=name, what=kind,
            game="sample", game_folder_unchanged=True)))
        (folder / "ignore.exe").write_bytes(b"excluded")
        return path

    def send(self, batch, dry):
        return H.send_to_kronos(batch.name, batch, self.client, base=self.base,
            validator=lambda _: {"status":"PASS"}, proc_lister=lambda: [], dry_run=dry)

    def test_every_category(self):
        for kind in B.PRIMARY:
            with self.subTest(kind=kind):
                batch = B.reserve(self.base, {})
                path = self.item(batch, kind, "one")
                B.finish(batch, "sample", kind, 1)
                self.assertTrue(self.send(batch, True).ok)
                self.assertFalse((self.client / "blackwing_handoff" / batch.name).exists())
                result = self.send(batch, False)
                self.assertTrue(result.ok, result.errors)
                out = Path(result.target_dir)
                self.assertEqual((out / path.relative_to(batch)).read_bytes(), b"fixture")
                self.assertFalse(list(out.rglob("*.exe")))
                self.assertFalse(list(out.rglob("export_report.json")))

    def test_multi_and_missing(self):
        batch = B.reserve(self.base, {})
        path = self.item(batch, "weapons", "one")
        self.item(batch, "weapons", "two")
        with self.assertRaises(ValueError):
            B.finish(batch, "sample", "weapons", 3)
        self.assertEqual(B.finish(batch, "sample", "weapons", 2), 2)
        path.write_bytes(b"changed-size")
        self.assertFalse(self.send(batch, False).ok)

    def test_wrong_category_and_changed_install(self):
        batch = B.reserve(self.base, {})
        path = self.item(batch, "sounds", "one")
        with self.assertRaises(ValueError):
            B.finish(batch, "sample", "characters", 1)
        report = path.parents[1] / "export_report.json"
        report.write_text(report.read_text().replace("true", "false"))
        with self.assertRaises(ValueError):
            B.finish(batch, "sample", "sounds", 1)


if __name__ == "__main__":
    unittest.main()
