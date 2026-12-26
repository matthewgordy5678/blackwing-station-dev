import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import bw_map_intake as intake


class MapIntake(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.src = self.base / "exports/any_game/sample/plaza"
        self.src.mkdir(parents=True)
        (self.src / "floor.obj").write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
        (self.src / "export_report.json").write_text(json.dumps(dict(what="maps", game_packs_unchanged=True)))
        (self.src / "lighting.json").write_text('{"lights":[]}')
        (self.src / "private.txt").write_text("excluded")

    def stage(self):
        return intake.stage(self.base, {}, [], self.src, "sample", "plaza")

    def test_handoff(self):
        self.assertEqual(list(intake.available(self.base)), [(self.src, "sample", "plaza")])
        before = {p:p.read_bytes() for p in self.src.iterdir()}
        row = self.stage()
        self.assertEqual(list(intake.saved(self.base)), [row])
        client = self.base / "test_client"
        client.mkdir()
        for dry in (True, False):
            r = intake.handoff.send_to_kronos(row["host_map_id"], self.base / row["output_folder"],
                client, base=self.base, dry_run=dry, proc_lister=lambda: [], validator=lambda _: {"status":"PASS"})
            self.assertTrue(r.ok, r.errors)
            if dry:
                self.assertFalse(list(client.iterdir()))
        out = Path(r.target_dir)
        for key in ("floor.obj", "lighting.json", "models.json", "tour_summary.json"):
            self.assertTrue((out/key).is_file())
        self.assertFalse((out/"private.txt").exists())
        self.assertEqual(before, {p:p.read_bytes() for p in self.src.iterdir()})
        with self.assertRaises(ValueError):
            self.stage()

    def test_non_map(self):
        (self.src / "export_report.json").write_text('{"what":"weapons"}')
        self.assertFalse(list(intake.available(self.base)))
        with self.assertRaises(ValueError):
            self.stage()

    def test_bad_geometry(self):
        (self.src / "floor.obj").write_text("empty")
        with self.assertRaises(ValueError):
            self.stage()

    def test_guard_install(self):
        with self.assertRaises(ValueError):
            intake.stage(self.base, {"game_mounts":{"x":{"install_path":str(self.base)}}},
                         [], self.src, "sample", "plaza")


if __name__ == "__main__":
    unittest.main()
