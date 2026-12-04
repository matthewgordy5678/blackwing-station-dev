"""Tests for the Universal SDK's evidence-based loader backend contract."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import bw_universal_sdk as sdk
from asset_loading_backends import BackendCapabilityError, BackendUnavailableError


class AssetLoadingBackendTests(unittest.TestCase):
    def test_discovery_separates_offline_overlay_and_blocked_native(self):
        rows = {row["backend_id"]: row for row in sdk.list_loading_backends("bo7")}
        self.assertEqual(rows["kronos_overlay"]["availability"], "available_limited")
        self.assertEqual(rows["bo7_native_assets"]["availability"], "blocked")
        self.assertFalse(rows["bo7_native_assets"]["selectable"])
        self.assertFalse(rows["bo7_native_assets"]["runtime_tested"])
        reported = rows["nebula_reported_offline"]
        self.assertEqual(reported["availability"], "blocked_security_policy")
        self.assertFalse(reported["selectable"])
        self.assertFalse(reported["runtime_tested"])
        self.assertEqual(reported["offline_compatibility"], "reported_only_not_independently_verified")
        self.assertEqual(reported["online_compatibility"], "blocked_not_authorized_or_tested")
        self.assertIn("publisher-signature", reported["limitation"])
        self.assertNotIn("bo3_offline_package", rows)
        offline = {row["backend_id"]: row for row in sdk.list_loading_backends("bo3")}
        self.assertEqual(offline["bo3_offline_package"]["availability"], "available_offline")

    def test_native_custom_model_and_texture_request_fails_closed(self):
        with self.assertRaisesRegex(BackendUnavailableError, "blocked"):
            sdk.select_loading_backend("bo7_native_assets", "bo7")
        with self.assertRaises(BackendCapabilityError) as ctx:
            sdk.require_loading_capabilities(
                "kronos_overlay", ["custom_models", "world_textures"], "bo7"
            )
        message = str(ctx.exception)
        self.assertIn("custom_models=unsupported", message)
        self.assertIn("world_textures=unsupported", message)
        self.assertIn("does not load custom BO3 assets", message)

    def test_reported_nebula_route_is_never_selectable(self):
        with self.assertRaisesRegex(BackendUnavailableError, "publisher-signature"):
            sdk.select_loading_backend("nebula_reported_offline", "bo7")

    def test_kronos_overlay_only_accepts_limited_script_and_artwork_capabilities(self):
        backend = sdk.require_loading_capabilities(
            "kronos_overlay", ["scripts", "ui_artwork"], "bo7"
        )
        self.assertEqual(backend.mode, "scripted_overlay")
        for blocked in (
            "materials", "geometry", "lighting", "characters", "weapons",
            "animations", "collision", "navigation", "map_registration", "launching",
        ):
            with self.subTest(capability=blocked):
                with self.assertRaises(BackendCapabilityError):
                    sdk.require_loading_capabilities("kronos_overlay", [blocked], "bo7")

    def test_backend_target_mismatch_is_rejected(self):
        with self.assertRaisesRegex(BackendUnavailableError, "targets bo7"):
            sdk.select_loading_backend("kronos_overlay", "bo3")


if __name__ == "__main__":
    unittest.main()
