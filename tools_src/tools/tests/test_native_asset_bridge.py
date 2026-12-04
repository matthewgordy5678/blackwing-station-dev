import json
import tempfile
import unittest
from pathlib import Path

from tools.native_asset_bridge import (scan_kronos, prepare_single_asset,
                                       validate_adapter_contract, inspect_fastfile_structure,
                                       validate_native_asset_sample)


def _synthetic_ff():
    import struct
    from tools.re import bo7_ff_reader as ff
    data = bytearray(0xE0)
    struct.pack_into("<Q", data, 0, ff.IW_FF_MAGIC)
    struct.pack_into("<IIII", data, 8, 0x19, 1, 0, 0)
    struct.pack_into("<QQ", data, 0x38, 3, 0)
    data.extend(struct.pack("<I", ff.IWC) + b"\0" * 7 + b"\x01")
    data.extend(struct.pack("<III", 3, 3, 0) + b"abc" + b"\0" + b"\0" * 12)
    return bytes(data)


class NativeAssetBridgeTests(unittest.TestCase):
    def test_scan_reports_supported_script_image_paths_and_blockers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "kronos"
            mod = root / "mods" / "sample"
            for name in ("scripts", "lua", "images"):
                (mod / name).mkdir(parents=True)
            (mod / "mod.json").write_text('{"name":"sample"}')
            (mod / "scripts" / "x.gsc").write_text("")
            (mod / "images" / "x.png").write_bytes(b"png")
            (root / "Assets" / "Models").mkdir(parents=True)
            (root / "launcher_manifest.txt").write_text("kronos 1\nversion v1.42\n")
            result = scan_kronos(root)
            self.assertEqual(result["installation_version"], "v1.42")
            self.assertIn("scripts/*.gsc", result["documented_mod_file_paths"])
            self.assertFalse(result["features"]["world_geometry"]["supported"])
            self.assertFalse(result["supported_interfaces"]["stock_mod_zones"]["supported"])
            self.assertTrue(result["read_only"])

    def test_sample_manifest_hashes_originals_without_copying(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model = root / "m.xmodel_export"; model.write_text("ORIGINAL MODEL")
            texture = root / "m.png"; texture.write_bytes(b"ORIGINAL TEXTURE")
            result = prepare_single_asset(model, [texture], root / "out")
            self.assertEqual(result["status"], "prepared_offline_not_loadable")
            self.assertFalse(result["registered"])
            self.assertFalse(result["files"][0]["copied"])
            self.assertTrue(model.exists() and texture.exists())

    def test_contract_requires_documented_offline_versioned_interface(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "contract.json"
            path.write_text(json.dumps({"schema": "blackwing_native_asset_adapter/1", "offline_only": True,
                "provider": "Kronos", "version": "vX", "documentation": "official", "accepted_formats": ["test"], "capabilities": ["model"]}))
            self.assertEqual(validate_adapter_contract(path)["status"], "contract_present_adapter_review_required")

    def test_fastfile_inspector_is_read_only_and_marks_signature_and_dependencies_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "candidate.ff"
            source.write_bytes(_synthetic_ff())
            before = source.read_bytes()
            report = inspect_fastfile_structure(source)
            self.assertTrue(report["valid"], report["errors"])
            self.assertEqual(report["block_count"], 1)
            self.assertEqual(report["publisher_signature_validation"], "not_performed")
            self.assertEqual(report["dependency_inventory"], "not_available_from_container_header_only")
            self.assertEqual(source.read_bytes(), before)

    def test_fastfile_inspector_rejects_non_ff_without_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "candidate.bin"
            source.write_bytes(b"original")
            with self.assertRaisesRegex(ValueError, "Choose a .ff"):
                inspect_fastfile_structure(source)
            self.assertEqual(source.read_bytes(), b"original")

    def test_glb_sample_preparation_works_when_bridge_test_runs_alone(self):
        import tempfile
        from tools.tests.test_xmodel_payload_adapter import _write_test_glb
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            texture = root / "wall.png"
            texture.write_bytes(b"source image bytes")
            source = root / "map.glb"
            _write_test_glb(source, texture)
            report = prepare_single_asset(source, [], root / "out",
                                          mesh_name="world/t7_wood_burned",
                                          asset_id="bw_test_wall",
                                          max_chunk_vertices=4, max_chunk_triangles=2)
            self.assertEqual(report["mesh_payload"]["triangle_count"], 12)
            self.assertFalse(report["native_bo7_registered"])
            self.assertTrue((Path(report["output_dir"]) / "model.obj").is_file())
            segments = report["mesh_segmentation"]["outputs"]
            self.assertEqual(report["mesh_segmentation"]["chunk_count"], 6)
            self.assertEqual(sum(row["triangle_count"] for row in segments), 12)
            self.assertTrue(all((Path(report["output_dir"]) / row["path"]).is_file() for row in segments))
            validation = validate_native_asset_sample(report["output_dir"])
            self.assertTrue(validation["valid"], validation["errors"])
            self.assertEqual(validation["mesh_segment_count"], 6)
            texture_path = Path(report["output_dir"]) / report["textures"][0]["package_path"]
            texture_path.write_bytes(b"changed after packaging")
            changed = validate_native_asset_sample(report["output_dir"])
            self.assertFalse(changed["valid"])
            self.assertTrue(any("SHA-256 mismatch" in error for error in changed["errors"]))


if __name__ == "__main__":
    unittest.main()
