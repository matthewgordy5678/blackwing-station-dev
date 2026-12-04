"""test_godot_play.py - Copy, Paste and Play of the standalone (Godot) version, played by the computer without a window (about 1 minute).
Uses a temporary folder and a temporary clipboard. Skipped when Godot or the map is not on this PC. BW_EXPORTER=<file> tests a draft."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import godot_play_check as G  # noqa: E402

MAP = os.environ.get("BW_TEST_MAP") or os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak", "zm_battlefront_outbreak",
                                                  "map_source", "zm", "zm_battlefront_mustafar.map")


@unittest.skipUnless(os.path.isfile(G.GODOT) and os.path.isfile(MAP), "Godot or the map is not here")
class T(unittest.TestCase):
    def test_copy_paste_play(self):
        out = tempfile.mkdtemp(prefix="bw_godot_test_")
        try:
            a = [sys.executable, os.path.join(TOOLS, "godot_play_check.py"), MAP, "--name", "test_map", "--out", out, "--seconds", "60"]
            if os.environ.get("BW_EXPORTER"):
                a += ["--exporter", os.environ["BW_EXPORTER"]]
            r = subprocess.run(a, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900, creationflags=G.NOWIN)
            self.assertEqual(r.returncode, 0, r.stdout[-2500:] + r.stderr[-1000:])
        finally:
            shutil.rmtree(out, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
