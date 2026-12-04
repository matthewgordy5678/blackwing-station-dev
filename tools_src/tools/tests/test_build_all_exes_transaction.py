import tempfile
import unittest
from pathlib import Path

from tools.build_all_exes import promote_exe


class PromoteExeTransactionTests(unittest.TestCase):
    def test_failed_smoke_does_not_replace_existing_exe(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            candidate, published = root / "candidate.exe", root / "tool.exe"
            candidate.write_bytes(b"new-but-broken")
            published.write_bytes(b"known-good")
            result = promote_exe(candidate, published, run_smoke=True,
                                 smoke_fn=lambda _p: (False, "intentional fixture failure"))
            self.assertFalse(result["ok"])
            self.assertTrue(result["previous_exe_preserved"])
            self.assertEqual(published.read_bytes(), b"known-good")

    def test_success_backs_up_and_atomically_promotes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            candidate, published = root / "candidate.exe", root / "tool.exe"
            candidate.write_bytes(b"new-good")
            published.write_bytes(b"old-good")
            result = promote_exe(candidate, published, run_smoke=True,
                                 smoke_fn=lambda _p: (True, "ok"))
            self.assertTrue(result["ok"])
            self.assertEqual(published.read_bytes(), b"new-good")
            self.assertTrue(result["backup"])
            self.assertEqual(Path(result["backup"]).read_bytes(), b"old-good")
            self.assertEqual(len(result["sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
