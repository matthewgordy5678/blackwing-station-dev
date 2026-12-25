"""cod_targets: packing the BO7 scripts takes minutes; it is not cut off, and a run that fails says that the game has the old scripts. Nothing is installed here."""
import os
import subprocess
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cod_targets as CT  # noqa: E402

GUARD = types.SimpleNamespace(game_running=lambda: False)


class Pack(unittest.TestCase):
    def go(self, run):
        with mock.patch.dict(sys.modules, change_guard=GUARD), mock.patch.object(CT.subprocess, "run", run):
            return CT.install_for_target("bo7", log=lambda *_: None)

    def test_long_limit(self):
        seen = []

        def run(cmd, **k):
            if "install" in cmd:
                seen.append(k["timeout"])
            return subprocess.CompletedProcess(cmd, 0, "INSTALLED", "")
        r = self.go(run)
        self.assertTrue(r["ok"] and r["installed"])
        self.assertEqual(seen, [CT.LONG])
        self.assertGreaterEqual(CT.LONG, 1800)

    def test_never_ends(self):
        def run(cmd, **k):
            if "install" in cmd:
                raise subprocess.TimeoutExpired(cmd, k["timeout"])
            return subprocess.CompletedProcess(cmd, 0, "", "")
        r = self.go(run)
        self.assertFalse(r["ok"] or r["installed"])
        self.assertIn("gsc_bundle.py did not end", r["tail"])
        self.assertIn("NOT packed again", r["note"])

    def test_failed(self):
        r = self.go(lambda cmd, **k: subprocess.CompletedProcess(cmd, 1, "GetZero 3", ""))
        self.assertFalse(r["ok"])
        self.assertIn("NOT packed again", r["note"])

    def test_export_step(self):
        def run(cmd, **k):
            raise subprocess.TimeoutExpired(cmd, 1)
        with mock.patch.object(CT.subprocess, "run", run):
            r = CT.export_for_target("bo7", log=lambda *_: None)
        self.assertFalse(r["ok"])
        self.assertIn("did not end", r["steps"][0]["tail"])


if __name__ == "__main__":
    unittest.main()
