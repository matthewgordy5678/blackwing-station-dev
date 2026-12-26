"""Tests for bw_ownmap_host_check.py with synthetic mod packages."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent.parent / "bw_ownmap_host_check.py"
spec = importlib.util.spec_from_file_location("hostcheck", TOOL)
hc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hc)


def make_mod(root: Path, name: str, data: dict | None):
    d = root / name
    d.mkdir(parents=True)
    if data is not None:
        (d / "mod.json").write_text(json.dumps(data), encoding="utf-8")
    return d


class HostCheckTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def test_ready(self):
        make_mod(self.root, "kino_a", {"zone_maps": ["zm_blackwing_test"]})
        rows = hc.audit(self.root, "zm_blackwing_test")["mods"]
        self.assertEqual(rows[0]["status"], "READY")

    def test_missing(self):
        make_mod(self.root, "kino_b", {"zone_maps": ["zm_sat_firefly"]})
        rows = hc.audit(self.root, "zm_blackwing_test")["mods"]
        self.assertEqual(rows[0]["status"], "MISSING")

    def test_no_maps(self):
        make_mod(self.root, "kino_c", {"name": "no maps here"})
        rows = hc.audit(self.root, "zm_blackwing_test")["mods"]
        self.assertEqual(rows[0]["status"], "NO_MAPS")

    def test_own_map(self):
        make_mod(self.root, "bw_native_test",
                 {"own_map": {"name": "zm_blackwing_test",
                              "zones": ["a", "b", "c", "d", "e", "f"]}})
        rows = hc.audit(self.root, "zm_blackwing_test")["mods"]
        self.assertEqual(rows[0]["status"], "OWN_MAP")
        self.assertEqual(rows[0]["zones"], 6)

    def test_nested_zone_maps(self):
        make_mod(self.root, "kino_d",
                 {"zones": {"zone_maps": ["zm_blackwing_test"]}})
        rows = hc.audit(self.root, "zm_blackwing_test")["mods"]
        self.assertEqual(rows[0]["status"], "READY")


if __name__ == "__main__":
    unittest.main()
