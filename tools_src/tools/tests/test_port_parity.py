import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from map_port import gate, install


class Fidelity(unittest.TestCase):
    def test_one_missing(self):
        points = [[i, 0, 0] for i in range(1001)]
        links = [[i+1] for i in range(999)] + [[], []]
        rows, _ = gate.tour({"start":points[0]}, {"points":points,"links":links})
        self.assertFalse(gate.passed(rows))
        self.assertNotIn("(100%)", str(rows))
        links[999] = [1000]
        rows, _ = gate.tour({"start":points[0]}, {"points":points,"links":links})
        self.assertTrue(gate.passed(rows))

    def test_legacy_rounded(self):
        checks = [dict(group="tour", ok=True, text="1000 of 1001 walk points can be reached (100%)")]
        self.assertIn("1000/1001", install.parity_notice(checks))

    def test_offline_only(self):
        checks = [dict(group=g, ok=True, text="5 of 5 walk points can be reached") for g in ("tour","walk")]
        checks.append(dict(group="invisible walls",ok=True,text="nothing solid stands in one of the 10 walkways"))
        result = install.parity_review(checks)
        self.assertEqual(result["status"], "offline_checks_only")
        self.assertFalse(result["release_verified"])
        checks.append(dict(group="zombie walk",ok=False,must=False,text="fallback"))
        self.assertEqual(install.parity_review(checks)["status"], "needs_review")

    def test_empty(self):
        self.assertEqual(install.parity_review([])["status"], "needs_review")

    def test_release_rejects_declared_loss(self):
        import bw_conversion_fidelity as fidelity
        report = {"evidence":{"state":"production"}, "loss_ledger":[{"asset_id":"missing"}]}
        codes = {e["code"] for e in fidelity.validate_report(report)["errors"]}
        self.assertTrue({"production_loss","production_coverage"} <= codes)

    def test_package_notice(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "example"
            hand = install.make(None, "demo", "Example", str(path), {}, {}, {}, {}, [])
            self.assertFalse(hand["fidelity_review"]["release_verified"])
            self.assertIn("TEST BUILD ONLY", (path/"README.txt").read_text())
