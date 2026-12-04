from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from asset_source_qa import run_source_qa  # noqa: E402


def write_glb(path: Path):
    document = {"asset": {"version": "2.0"}, "nodes": [], "skins": [], "animations": [], "accessors": []}
    payload = json.dumps(document, separators=(",", ":")).encode("utf-8")
    payload += b" " * ((4 - len(payload) % 4) % 4)
    chunk = struct.pack("<II", len(payload), 0x4E4F534A) + payload
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(chunk)) + chunk)


class AssetSourceQATests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_material_report_is_exposed_and_stays_offline(self):
        from PIL import Image
        image = self.root / "brick.png"
        Image.new("RGB", (4, 4), (100, 90, 80)).save(image)
        source = self.root / "materials.json"
        source.write_text(json.dumps([{"name": "brick", "albedo": {"path": image.name}}]), encoding="utf-8")
        out = self.root / "report.json"
        result = run_source_qa("materials", str(source), str(out))
        report = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(result["total_materials"], 1)
        self.assertEqual(result["mode"], "offline_source_mapping_only")
        self.assertFalse(result["native_bo7_verified"])
        self.assertFalse(report["native_bo7_verified"])

    def test_animation_report_checks_structure_not_playback(self):
        source = self.root / "rig.glb"
        write_glb(source)
        out = self.root / "rig_report.json"
        result = run_source_qa("animation", str(source), str(out))
        self.assertTrue(result["structurally_valid"])
        self.assertEqual(result["mode"], "offline_structure_check_only")
        self.assertFalse(result["native_bo7_verified"])
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["bo7_runtime_anim_status"],
                         "NOT_TESTED_REQUIRES_AUTHORIZED_LIVE_XANIM_TEST")

    def test_lighting_report_preserves_values_without_runtime_claim(self):
        source = self.root / "source.map_ents"
        source.write_text('{ "classname" "light" "origin" "1 2 3" "_color" "1 0.5 0.25" "light" "200" }',
                          encoding="utf-8")
        out = self.root / "lighting_report.json"
        result = run_source_qa("lighting", str(source), str(out))
        report = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(result["light_count"], 1)
        self.assertFalse(result["native_bo7_verified"])
        self.assertFalse(report["runtime_verified"])
        self.assertEqual(report["lights"][0]["origin_xyz"], [1.0, 2.0, 3.0])

    def test_report_path_cannot_overwrite_source(self):
        source = self.root / "materials.json"
        source.write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "must not overwrite"):
            run_source_qa("materials", str(source), str(source))
        self.assertEqual(source.read_text(encoding="utf-8"), "[]")

    def test_unknown_kind_is_rejected(self):
        source = self.root / "source"
        source.write_text("data", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Unsupported source QA kind"):
            run_source_qa("runtime_load", str(source), str(self.root / "out.json"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
