import pathlib
import sys
import tempfile
import unittest

TOOLS = pathlib.Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import own_map_package
import write_minimal_collisiontile


class OwnMapPackageGuardTests(unittest.TestCase):
    def test_preflight_does_not_claim_runtime_or_package_success(self):
        report = own_map_package.package_preflight("zm_bw_native_test_01")
        self.assertEqual(report["status"], "blocked_unverified_native_world_package")
        self.assertFalse(report["ready"])
        self.assertFalse(report["native_bo7_verified"])
        self.assertFalse(report["output_created"])
        self.assertGreaterEqual(len(report["blockers"]), 5)

    def test_legacy_package_cli_path_writes_nothing(self):
        with tempfile.TemporaryDirectory() as temp:
            output = pathlib.Path(temp) / "must_not_exist"
            report = own_map_package.main("zm_bw_native_test_01", str(output))
            self.assertFalse(report["ready"])
            self.assertFalse(output.exists())

    def test_collision_placeholder_fails_closed_without_output(self):
        self.assertEqual(
            write_minimal_collisiontile.STATUS,
            "blocked_retired_generic_collisiontile_template",
        )
        with tempfile.TemporaryDirectory() as temp:
            target = pathlib.Path(temp) / "collisiontile.bin"
            with self.assertRaises(NotImplementedError):
                write_minimal_collisiontile.write_minimal_collisiontile(
                    str(target), b"x" * 16
                )
            self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
