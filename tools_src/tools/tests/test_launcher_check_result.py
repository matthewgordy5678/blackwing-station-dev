"""Class-selection persistence in disposable export folders only."""
import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
launcher = runpy.run_path(str(ROOT / "blackwing_launcher.pyw"))


class CheckResult(unittest.TestCase):
    def test_persist_and_reload(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            dest = root / "exports/logs/last_class_selection.json"
            for count, code in ((738, 0), (737, 1), (738, 1)):
                launcher["record_selection"](root, dict(baseline=count, code=code, added=[739], names={"739": "PRIVATE"}))
                saved = json.loads(dest.read_bytes())
                self.assertEqual((saved["passed"], saved["total"], saved["newer"]), (count, 738, 1))
                self.assertEqual(saved["ok"], code == 0)
                self.assertNotIn("PRIVATE", dest.read_text())
                self.assertIn(f"Offline Class-Selection Tests: {count}/738", launcher["updates"].summary(root))
            self.assertFalse((root / "launcher_config.json").exists())

    def test_failed_replace_preserves_previous_counts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            dest = root / "exports/logs/last_class_selection.json"
            record = launcher["record_selection"]
            record(root, dict(baseline=738, code=0, added=[]))
            before = dest.read_bytes()
            with patch("os.replace", side_effect=PermissionError), self.assertRaises(PermissionError):
                record(root, dict(baseline=737, code=1, added=[]))
            self.assertEqual(dest.read_bytes(), before)
            self.assertEqual(list(dest.parent.iterdir()), [dest])


if __name__ == "__main__":
    unittest.main()
