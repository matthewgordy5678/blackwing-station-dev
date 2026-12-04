"""Unit tests for the unified 9-CoD target registry, Cross-Game Copy & Paste, and all new exporters."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

TOOLS = Path(r"C:\BO7 Kronos\blackwing_bo7_prototype\tools")
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import cod_clipboard as CC  # noqa: E402
import cod_targets as CT  # noqa: E402
import bw_compat as BW  # noqa: E402
import coverage_matrix as CM  # noqa: E402
import fx_lighting_bo3_export as FX3  # noqa: E402
import game_targets as GT  # noqa: E402
import iw_classic_gen as IC  # noqa: E402
import iw_mods_gen as IWM  # noqa: E402
import oldcod_content_gen as OC  # noqa: E402
import t6_content_gen as T6C  # noqa: E402


class AllCodUnifiedTests(unittest.TestCase):
    def test_all_9_cods_supported_and_online_blocked(self) -> None:
        self.assertEqual(len(CT.SUPPORTED_CODS), 9)
        for g in ("bo7", "bo3", "waw", "bo1", "bo2", "iw4x", "iw5", "cod4", "cod2"):
            self.assertEqual(CT.normalize_cod(g), g)
        for blocked in ("bo4", "coldwar", "vanguard", "mw2019", "mw2022", "mw3_2023", "bo6", "bo7_online", "warzone"):
            with self.assertRaises(ValueError):
                CT.normalize_cod(blocked)

    def test_zero_gaps_in_coverage_matrix(self) -> None:
        rows = CM.matrix()
        summ = CM.summary(rows)
        for g, stats in summ.items():
            self.assertEqual(stats["gap"], 0, f"{g} still has gaps: {stats}")
        self.assertEqual(summ["bo7"]["partial"], 0)
        self.assertEqual(summ["bo7"]["done"], 28)

    def test_all_registered_tools_have_cod_targets(self) -> None:
        audit = CT.audit_all_65_registry_tools()
        self.assertGreaterEqual(audit["total_registry_tools"], 66)
        self.assertEqual(audit["total_registry_tools"], audit["tools_with_cod_targets"])

    def test_compatibility_checks_never_fake_in_game_verification(self) -> None:
        r1 = CT.check_compatibility("character", "bo3", "cod4")
        self.assertTrue(r1["ok"])
        self.assertFalse(r1["verified_in_game"])
        self.assertEqual(r1["limits"]["bones"], 128)

        r2 = CT.check_compatibility("texture", "bo3", "bo2")
        self.assertFalse(r2["ok"])
        self.assertEqual(r2["verdict"], "unsupported")

        r3 = CT.check_compatibility("map", "bo3", "bo7")
        self.assertTrue(r3["ok"])
        self.assertEqual(r3["verdict"], "partial_lookalike")

    def test_t6_bo2_all_exporters_lint_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for k in T6C.KINDS:
                r = T6C.export(k, out=tmp, say=lambda _m: None)
                self.assertTrue(os.path.isdir(r["out"]))

    def test_iw4x_and_iw5_guns_and_box_lint_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for g in ("iw4x", "iw5"):
                r = IWM.run(g, out=os.path.join(tmp, g))
                self.assertTrue(r["ok"], r["errors"])
                self.assertEqual(r["errors"], [])
                self.assertTrue(os.path.isfile(os.path.join(r["out"], "scripts", "bw_guns.gsc")))
                self.assertTrue(os.path.isfile(os.path.join(r["out"], "scripts", "bw_box.gsc")))

    def test_waw_bo1_cod4_cod2_bo3_new_exporters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for k in ("mode", "fx_lighting", "door_debris", "trap", "powerup"):
                r = OC.export(k, "waw", out=os.path.join(tmp, "oldcod"), say=lambda _m: None)
                self.assertTrue(os.path.isdir(r["out"]))
            r_v4 = IC.export("voice", "cod4", out=os.path.join(tmp, "iwc"), say=lambda _m: None)
            r_c4 = IC.export("character", "cod4", out=os.path.join(tmp, "iwc"), say=lambda _m: None)
            r_v2 = IC.export("voice", "cod2", out=os.path.join(tmp, "iwc"), say=lambda _m: None)
            self.assertTrue(os.path.isdir(r_v4["out"]))
            self.assertTrue(os.path.isdir(r_c4["out"]))
            self.assertTrue(os.path.isdir(r_v2["out"]))
            r_fx3 = FX3.export(out=os.path.join(tmp, "bo3_fx"), say=lambda _m: None)
            self.assertTrue(r_fx3["ok"])

    def test_clipboard_copy_and_paste_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_clip = CC.CLIPBOARD_PATH
            try:
                CC.CLIPBOARD_PATH = Path(tmp) / "cb.json"
                it = CC.copy_asset("mode", "bo7", "outbreak")
                r = CC.paste_asset("bo2", clip_id=it["id"], out_dir=os.path.join(tmp, "p"), log=lambda _m: None)
                self.assertTrue(r["ok"])
                self.assertFalse(r["verified_in_game"])
                self.assertTrue(os.path.isfile(os.path.join(r["out"], "clipboard_paste_report.json")))
            finally:
                CC.CLIPBOARD_PATH = old_clip

    def test_bo3_to_bo7_map_paste_preserves_offline_and_flags_runtime_blocker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src_dir = Path(tmp) / "bo3_map"
            src_dir.mkdir()
            (src_dir / "zm_demo.map").write_text('''iwmap 4
// entity 0
{
"classname" "worldspawn"
// brush 0
{
( 0 0 0 ) ( 0 1 0 ) ( 1 1 0 ) test_mat 0 0 0 1 1
( 0 0 1 ) ( 1 0 1 ) ( 1 1 1 ) test_mat 0 0 0 1 1
( 0 0 0 ) ( 1 0 0 ) ( 1 0 1 ) test_mat 0 0 0 1 1
( 0 1 0 ) ( 0 0 1 ) ( 0 1 1 ) test_mat 0 0 0 1 1
( 0 0 0 ) ( 0 0 1 ) ( 0 1 1 ) test_mat 0 0 0 1 1
( 1 0 0 ) ( 1 1 0 ) ( 1 1 1 ) test_mat 0 0 0 1 1
}
}
''', encoding="utf-8")
            (src_dir / "zm_demo.gsc").write_text("function main(){}\n", encoding="utf-8")
            old_clip = CC.CLIPBOARD_PATH
            try:
                CC.CLIPBOARD_PATH = Path(tmp) / "cb.json"
                it = CC.copy_asset("map", "bo3", "zm_demo", path=str(src_dir / "zm_demo.map"))
                with patch.object(BW, "auto_asset_roots", return_value=[]):
                    r = CC.paste_asset("bo7", clip_id=it["id"], out_dir=os.path.join(tmp, "out"), log=lambda _m: None)
                self.assertTrue(r["ok"])
                self.assertFalse(r["verified_in_game"])
                self.assertFalse(r["details"]["runtime_ready"])
                self.assertEqual(r["details"]["delivery"], "blackwing_intermediate_packages")
                self.assertFalse(r["details"]["destination_native_export_created"])
                self.assertEqual(r["details"]["source_inventory_counts"]["map_source"], 1)
                self.assertEqual(r["details"]["runtime_status"], "blocked_no_verified_native_world_loader")
                package = Path(r["details"]["package_directory"]) / "zm_demo.bwmap.zip"
                self.assertTrue(package.is_file())
                with zipfile.ZipFile(package) as archive:
                    self.assertIsNone(archive.testzip())
                    manifest = json.loads(archive.read("map_intermediate.json"))
                    self.assertEqual(manifest["map"]["source_format"], "editable IWMap 4")
                    self.assertEqual(manifest["original_assets_substituted"], [])
            finally:
                CC.CLIPBOARD_PATH = old_clip

    def test_one_action_project_transfer_builds_packages_without_touching_source(self) -> None:
        map_text = '''iwmap 4
{"classname" "worldspawn"}
{
( 0 0 0 ) ( 0 1 0 ) ( 1 1 0 ) test 0 0 0 1 1
( 0 0 1 ) ( 1 0 1 ) ( 1 1 1 ) test 0 0 0 1 1
( 0 0 0 ) ( 1 0 0 ) ( 1 0 1 ) test 0 0 0 1 1
( 0 1 0 ) ( 0 1 1 ) ( 1 1 1 ) test 0 0 0 1 1
( 0 0 0 ) ( 0 0 1 ) ( 0 1 1 ) test 0 0 0 1 1
( 1 0 0 ) ( 1 1 0 ) ( 1 1 1 ) test 0 0 0 1 1
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source" / "kino"
            source.mkdir(parents=True)
            room = source / "spawn.map"
            room.write_text(map_text, encoding="utf-8")
            before = room.read_bytes()
            old_clip = CC.CLIPBOARD_PATH
            try:
                CC.CLIPBOARD_PATH = Path(tmp) / "clipboard.json"
                with patch.object(BW, "auto_asset_roots", return_value=[]):
                    result = CC.copy_and_paste_asset(
                        "map", "bo3", "bo7", "Kino", path=str(source),
                        out_dir=str(Path(tmp) / "out"), log=lambda _m: None,
                    )
                self.assertTrue(result["ok"], result.get("error"))
                self.assertTrue(result["quick_transfer"])
                self.assertEqual(result["conversion_status"], "offline_intermediate_packages")
                self.assertFalse(result["verified_in_game"])
                transfer = result["details"]
                self.assertEqual(transfer["converted_map_count"], 1)
                self.assertFalse(transfer["destination_native_export_created"])
                self.assertEqual(transfer["runtime_status"], "blocked_no_verified_native_world_loader")
                self.assertTrue(Path(transfer["package_directory"], "spawn.bwmap.zip").is_file())
                self.assertEqual(room.read_bytes(), before)
            finally:
                CC.CLIPBOARD_PATH = old_clip

    def test_empty_project_transfer_is_not_reported_as_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "empty_project"
            source.mkdir()
            old_clip = CC.CLIPBOARD_PATH
            try:
                CC.CLIPBOARD_PATH = Path(tmp) / "clipboard.json"
                with patch.object(BW, "auto_asset_roots", return_value=[]):
                    result = CC.copy_and_paste_asset(
                        "map", "bo3", "bo3", "Empty", path=str(source),
                        out_dir=str(Path(tmp) / "out"), log=lambda _m: None,
                    )
                self.assertFalse(result["ok"])
                self.assertIn("No supported editable map source", result["error"])
            finally:
                CC.CLIPBOARD_PATH = old_clip

    def test_generic_model_copy_is_labeled_as_preserved_not_native_conversion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "custom.obj"
            source.write_text("# original test mesh\n", encoding="utf-8")
            old_clip = CC.CLIPBOARD_PATH
            try:
                CC.CLIPBOARD_PATH = Path(tmp) / "clipboard.json"
                item = CC.copy_asset("model", "bo3", "test_mesh", path=str(source))
                result = CC.paste_asset("bo7", clip_id=item["id"], out_dir=str(Path(tmp) / "out"), log=lambda _m: None)
                self.assertTrue(result["ok"])
                self.assertEqual(result["conversion_status"], "preserved_intermediate_no_target_model_converter")
                self.assertFalse(result["details"]["native_target_export_created"])
                self.assertFalse(result["details"]["verified_in_game"])
                self.assertEqual(result["compat"]["verdict"], "partial_source_preservation")
                self.assertNotIn("stock_asset_standin", result["compat"]["conversions"])
                self.assertTrue((Path(result["out"]) / source.name).is_file())
            finally:
                CC.CLIPBOARD_PATH = old_clip

    def test_auto_detected_model_records_format_and_uses_source_preservation_route(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "custom_probe.glb"
            source.write_bytes(b"glTF\x02\x00\x00\x00")
            old_clip = CC.CLIPBOARD_PATH
            try:
                CC.CLIPBOARD_PATH = Path(tmp) / "clipboard.json"
                item = CC.copy_asset("auto", "bo3", "auto_mesh", path=str(source))
                self.assertEqual(item["kind"], "model")
                self.assertEqual(item["meta"]["detected_source_format"], "glb")
                result = CC.paste_asset("bo7", clip_id=item["id"], out_dir=str(Path(tmp) / "out"), log=lambda _m: None)
                self.assertTrue(result["ok"])
                self.assertEqual(result["conversion_status"], "preserved_intermediate_no_target_model_converter")
            finally:
                CC.CLIPBOARD_PATH = old_clip

    def test_transfer_help_never_starts_copy_or_conversion(self) -> None:
        with patch.object(CC, "copy_and_paste_asset", side_effect=AssertionError("help must not run a transfer")):
            with self.assertRaises(SystemExit) as raised:
                CC.main(["transfer", "--help"])
            self.assertEqual(raised.exception.code, 0)

    def test_bo7_install_refuses_when_game_is_running_or_status_is_uncertain(self) -> None:
        with patch("change_guard.game_running", return_value=True), patch.object(CT.subprocess, "run") as run:
            result = CT.install_for_target("bo7", staging_dir="unused", log=lambda _m: None)
        self.assertFalse(result["ok"])
        self.assertFalse(result["installed"])
        self.assertIn("Nothing was installed", result["note"])
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
