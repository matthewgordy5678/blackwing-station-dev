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

import bw_animation_converter as animation  # noqa: E402


def write_glb(path: Path, document: dict, binary: bytes = b"\0\0\0\0") -> None:
    json_chunk = json.dumps(document, separators=(",", ":")).encode("utf-8")
    json_chunk += b" " * ((4 - len(json_chunk) % 4) % 4)
    binary += b"\0" * ((4 - len(binary) % 4) % 4)
    chunks = [struct.pack("<II", len(json_chunk), animation._JSON_CHUNK) + json_chunk]
    if binary:
        chunks.append(struct.pack("<II", len(binary), 0x004E4942) + binary)
    body = b"".join(chunks)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body)


def valid_document() -> dict:
    return {
        "asset": {"version": "2.0", "generator": "test fixture"},
        "buffers": [{"byteLength": 4}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 4}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "MAT4"},
            {"bufferView": 0, "componentType": 5126, "count": 2, "type": "SCALAR"},
            {"bufferView": 0, "componentType": 5126, "count": 2, "type": "VEC3"},
        ],
        "nodes": [
            {"name": "j_mainroot", "children": [1, 2]},
            {"name": "j_head"},
            {"name": "j_spine4"},
        ],
        "skins": [{"name": "test_rig", "skeleton": 0, "joints": [0, 1, 2], "inverseBindMatrices": 0}],
        "animations": [{
            "name": "idle",
            "samplers": [{"input": 1, "output": 2, "interpolation": "LINEAR"}],
            "channels": [{"sampler": 0, "target": {"node": 1, "path": "translation"}}],
        }],
    }


class AnimationConverterValidationTests(unittest.TestCase):
    def test_reports_valid_skin_and_animation_references_without_claiming_runtime_playback(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, report_path = root / "valid.glb", root / "report.json"
            write_glb(source, valid_document())
            result = animation.inspect_glb_rig(str(source), str(report_path))
            report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertTrue(result["structurally_valid"])
        self.assertEqual(result["mapped_bones"], 3)
        self.assertTrue(report["structural_validation"]["valid"])
        self.assertEqual(report["animation_summaries"][0]["channels"][0]["target_name"], "j_head")
        self.assertEqual(report["mapping_mode"], "name_based_inventory_only_no_animation_retargeting")
        self.assertEqual(report["bo7_runtime_anim_status"], "NOT_TESTED_REQUIRES_AUTHORIZED_LIVE_XANIM_TEST")
        self.assertEqual(report["godot_runtime_anim_status"], "GLTF_STRUCTURE_INSPECTED_NOT_RUN_IN_GODOT")

    def test_rejects_bad_header_and_declared_length(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bad.glb"
            path.write_bytes(b"not-a-glb-file")
            with self.assertRaisesRegex(ValueError, "not a binary glTF"):
                animation._read_glb_json(path)
            write_glb(path, valid_document())
            data = bytearray(path.read_bytes())
            struct.pack_into("<I", data, 8, len(data) + 4)
            path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "declared length"):
                animation._read_glb_json(path)

    def test_reports_bad_joint_sampler_target_and_cyclic_hierarchy(self):
        document = valid_document()
        document["nodes"][1]["children"] = [0]
        document["skins"][0]["joints"] = [0, 0, 99]
        document["animations"][0]["channels"][0]["sampler"] = 7
        document["animations"][0]["channels"].append({
            "sampler": 0, "target": {"node": 99, "path": "unknown"}
        })
        with tempfile.TemporaryDirectory() as temp:
            source, report_path = Path(temp) / "invalid.glb", Path(temp) / "invalid.json"
            write_glb(source, document)
            result = animation.inspect_glb_rig(str(source), str(report_path))
            report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertFalse(result["structurally_valid"])
        errors = "\n".join(report["structural_validation"]["errors"])
        self.assertIn("cycle", errors)
        self.assertIn("repeats joint", errors)
        self.assertIn("invalid joint", errors)
        self.assertIn("invalid sampler", errors)
        self.assertIn("invalid node", errors)
        self.assertIn("invalid target path", errors)

    def test_flags_inverse_bind_accessor_that_does_not_contain_float_mat4(self):
        document = valid_document()
        document["accessors"][0]["type"] = "VEC4"
        with tempfile.TemporaryDirectory() as temp:
            source, report_path = Path(temp) / "bad_skin.glb", Path(temp) / "report.json"
            write_glb(source, document)
            animation.inspect_glb_rig(str(source), str(report_path))
            report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertFalse(report["structural_validation"]["valid"])
        self.assertTrue(any("inverse bind accessor must be FLOAT MAT4" in e
                            for e in report["structural_validation"]["errors"]))


OLD = Path("E:/Blackwing_Temp/bo3_glb/_pre_winding_20261206/raygun_reload.glb")
NEW = Path("E:/Blackwing_Temp/bo3_glb/raygun_reload.glb")


@unittest.skipUnless(OLD.is_file() and NEW.is_file(), "original BO3 Ray Gun GLBs (old + rebuilt) not on this PC")
class PoseValidationOnOriginalAssets(unittest.TestCase):
    """Modernization (Claude 2, 2026-12-06): old vs upgraded output of the same original Ray Gun reload."""

    def _run(self, glb):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "r.json"
            result = animation.inspect_glb_rig(str(glb), str(out))
            return result, json.loads(out.read_text(encoding="utf-8"))["pose_validation"]

    def test_old_inside_out_build_is_reported(self):
        result, pose = self._run(OLD)
        self.assertEqual(result["pose_status"], "problems_found")
        self.assertIn("inside_out_faces", pose["problems"])

    def test_rebuilt_reload_passes_and_keeps_intentional_battery_hides(self):
        result, pose = self._run(NEW)
        self.assertEqual(result["pose_status"], "checked")
        self.assertGreater(pose["faces"]["share"], 0.99)
        self.assertIn("tag_battery_2_animate", pose["intentional_jump_bones"])
        self.assertEqual(pose["anim_conventions"]["anim_space"], "local")


if __name__ == "__main__":
    unittest.main()
