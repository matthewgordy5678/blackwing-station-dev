import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gsc_bundle as bundle
import gsc_port_core as core


class LinkEvidence(unittest.TestCase):
    def check(self, **change):
        result = dict(ok=True, missing=[], unproven=[], compile="")
        result.update(change)
        with patch.dict(bundle.os.environ, BW_SKIP_LINK_CHECK="0"), patch.object(core, "check", return_value=result):
            return bundle.link_problem("example.gscc", ".")

    def test_unknown(self):
        error = self.check(unproven=[dict(call="getdvarstring_not_there", why="no evidence")])
        self.assertIn("Unverified", error)
        self.assertIn("getdvarstring_not_there", error)

    def test_proven(self):
        self.assertEqual(self.check(), "")

    def test_refused(self):
        self.assertIn("refuse", self.check(missing=[dict(call="bad", why="refused")]))

    def test_incomplete(self):
        self.assertTrue(self.check(unproven=None))
        self.assertTrue(self.check(ok=False))
        self.assertTrue(self.check(compile="error"))

    def test_unavailable(self):
        with patch.dict(bundle.os.environ, BW_SKIP_LINK_CHECK="0"), patch.object(core, "check", side_effect=OSError("offline")):
            self.assertIn("unavailable", bundle.link_problem("example.gscc", "."))
