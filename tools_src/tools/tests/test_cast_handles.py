"""Resource lifetime checks for the shared CAST library, including failed I/O."""
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cast_reader import C


class Handles(unittest.TestCase):
    def test_round_trip(self):
        class Capture(io.BytesIO):
            def close(self):
                self.data = self.getvalue()
                super().close()

        target = Capture()
        clip = C.Cast()
        clip.CreateRoot()
        with patch.object(C, "open", return_value=target, create=True):
            clip.save("fixture.cast")
        self.assertTrue(target.closed)
        source = io.BytesIO(target.data)
        with patch.object(C, "open", return_value=source, create=True):
            result = C.Cast.load("fixture.cast")
        self.assertTrue(source.closed)
        self.assertEqual(len(result.Roots()), 1)

    def test_bad_header(self):
        source = io.BytesIO(bytes(16))
        with patch.object(C, "open", return_value=source, create=True):
            with self.assertRaisesRegex(Exception, "Invalid cast file magic"):
                C.Cast.load("bad.cast")
        self.assertTrue(source.closed)

    def test_write_error(self):
        target = io.BytesIO()
        clip = C.Cast()
        clip.CreateRoot()
        with patch.object(C, "open", return_value=target, create=True), patch.object(
                C.Root, "save", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                clip.save("fixture.cast")
        self.assertTrue(target.closed)
