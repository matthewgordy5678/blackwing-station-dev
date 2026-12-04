"""CLI help and explicit live-run authorization safety checks."""
import os
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

import auto_tester_core as AT  # noqa: E402
import bo3_weapons_to_bo7 as WEAPONS  # noqa: E402
import bo7_test_runner as TR  # noqa: E402
import box_maker_core as BOX  # noqa: E402
import overnight_tester as OT  # noqa: E402


class HelpIsReadOnly(unittest.TestCase):
    def test_map_test_help_does_not_plan_or_run_even_with_live_flags(self):
        with mock.patch.object(TR, "make_plan", side_effect=AssertionError("planned a live test")), \
                mock.patch.object(TR, "run", side_effect=AssertionError("ran a live test")):
            with self.assertRaises(SystemExit) as raised:
                TR.main(["--help", "--confirm-live-run"])
        self.assertEqual(raised.exception.code, 0)

    def test_live_map_test_cli_requires_confirmation_before_planning(self):
        with mock.patch.object(TR, "make_plan", side_effect=AssertionError("planned without authorization")):
            with self.assertRaises(SystemExit) as raised:
                TR.main(["--project", "does-not-exist.json"])
        self.assertEqual(raised.exception.code, 2)

    def test_auto_tester_help_does_not_create_runner(self):
        with mock.patch.object(AT, "Runner", side_effect=AssertionError("created runner from help")):
            self.assertEqual(AT.main(["--help"]), 0)

    def test_auto_tester_live_cli_requires_confirmation(self):
        with mock.patch.object(AT, "load_script", return_value={"name": "synthetic", "steps": [{"type": "launch"}]}), \
                mock.patch.object(AT, "validate_script", return_value=[]), \
                mock.patch.object(AT, "Runner", side_effect=AssertionError("created unauthorized runner")):
            self.assertEqual(AT.main(["--run", "synthetic"]), 2)

    def test_box_maker_help_precedes_build_and_install_flags(self):
        with mock.patch.object(BOX, "load_lists", side_effect=AssertionError("loaded build inputs")), \
                mock.patch.object(BOX, "stage_build", side_effect=AssertionError("built from help")), \
                mock.patch.object(BOX, "install", side_effect=AssertionError("installed from help")):
            self.assertEqual(BOX.main(["box_maker.pyw", "build", "--help", "--install"]), 0)

    def test_weapon_exporter_help_precedes_stage_and_install_flags(self):
        with mock.patch.object(WEAPONS, "stage_only", side_effect=AssertionError("staged from help")), \
                mock.patch.object(WEAPONS, "main", side_effect=AssertionError("converted from help")), \
                mock.patch.object(WEAPONS, "install", side_effect=AssertionError("installed from help")):
            self.assertEqual(WEAPONS.cli(["--stage-only", "--install", "--help"]), 0)


class LiveRunAuthorization(unittest.TestCase):
    def test_map_runner_refuses_before_path_lookup_or_preflight(self):
        with mock.patch.object(TR, "paths", side_effect=AssertionError("looked up live install paths")), \
                mock.patch.object(TR, "preflight", side_effect=AssertionError("ran preflight")):
            result = TR.run({}, dry_run=False, log=lambda _line: None)
        self.assertEqual(result["verdict"], "AUTHORIZATION_REQUIRED")
        self.assertTrue(result["authorization_required"])

    def test_overnight_refuses_before_bundle_lookup_or_state_changes(self):
        with mock.patch.object(OT, "pick_bundle", side_effect=AssertionError("opened a bundle")), \
                mock.patch.object(OT, "save_state", side_effect=AssertionError("wrote resume state")), \
                mock.patch.object(OT, "RunLock", side_effect=AssertionError("acquired live-run lock")):
            result = OT.run(OT.config(bundle="synthetic"), dry_run=False, log=lambda _line: None)
        self.assertTrue(result["authorization_required"])
        self.assertFalse(result["finished"])

    def test_auto_tester_runner_refuses_before_creating_results_or_launching(self):
        with tempfile.TemporaryDirectory(prefix="bw_live_gate_") as tmp:
            result_dir = os.path.join(tmp, "must-not-exist")
            script = {"name": "synthetic", "steps": [{"type": "launch"}]}
            runner = AT.Runner(script, {}, dry=False, folder=result_dir, launch_authorized=False)
            with mock.patch.object(runner, "st_launch", side_effect=AssertionError("launched game")):
                result = runner.run()
            self.assertEqual(result, "AUTHORIZATION REQUIRED")
            self.assertFalse(os.path.exists(result_dir))

    def test_overnight_live_run_passes_explicit_authorization_to_map_runner(self):
        import inspect
        self.assertIn("launch_authorized", inspect.signature(OT.run_maps).parameters)


if __name__ == "__main__":
    unittest.main()
