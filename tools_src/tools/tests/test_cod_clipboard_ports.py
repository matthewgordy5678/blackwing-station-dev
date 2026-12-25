"""Copy & Paste hands characters and guns to the porter in the right order (12-22). Run: py -3.12 -B tools/tests/test_cod_clipboard_ports.py"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cod_clipboard as CC  # noqa: E402
import cross_porter_core as CP  # noqa: E402


class T(unittest.TestCase):
    def paste(self, kind, dst):
        box = tempfile.mkdtemp(prefix="bw_clip_test_")
        src = os.path.join(box, "thing.obj")
        with open(src, "w") as f:
            f.write("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
        with patch.dict(os.environ, {"BW_PORTS_OUT": box}), patch.object(CC, "CLIPBOARD_PATH", Path(box, "c.json")):
            seen = {}
            real = CP.port_character if kind == "character" else CP.port_weapon

            def fake(*a, **k):
                import inspect
                seen.update(inspect.signature(real).bind(*a, **k).arguments)
                return {"ok": True, "out": box}
            with patch.object(CP, real.__name__, fake):
                CC.copy_and_paste_asset(kind, "waw", dst, "My Thing", src, out_dir=os.path.join(box, "o"), log=lambda _m: None)
        return seen

    def test_order(self):
        for kind in ("character", "weapon"):
            s = self.paste(kind, "bo1")
            self.assertEqual((s["name"], s["src"], s["dst"]), ("My Thing", "waw", "bo1"), kind)


if __name__ == "__main__":
    unittest.main()
