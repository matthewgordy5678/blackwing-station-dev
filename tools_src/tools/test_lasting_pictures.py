import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
H = Path(__file__).resolve().parent
sys.path.insert(0, str(H))
import mp_to_zm as Z
from PIL import Image

class T(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="lasting_", dir=os.environ.get("BW_TMP"))); self.log = []
        for n in ("export", "scratchpad", "out"): (self.d / n).mkdir()
        self.pic = {}
        for n, c in (("export/a", 10), ("scratchpad/a", 20)):
            self.pic[n] = str(self.d / (n + ".png")); Image.new("RGB", (4, 4), (c, 0, 0)).save(self.pic[n])
    def run_it(self, mats, doc=None):
        doc = doc or {}; r = Z.lasting_pictures(doc, {"materials": mats}, str(self.d / "out"), self.log.append); return r, doc
    def test_export_stays(self):
        m = [{"name": "x", "albedo": {"path": self.pic["export/a"]}}]; r, _ = self.run_it(m)
        self.assertEqual((r, m[0]["albedo"]["path"], self.log), ((0, 0, 0), self.pic["export/a"], []))
    def test_scratch_is_copied_and_survives(self):
        p = self.pic["scratchpad/a"]; m = [{"name": n, "albedo": {"path": p}, "normal": {"path": p}} for n in "xy"]
        r, doc = self.run_it(m, {"images": [{"uri": p.replace(os.sep, "/")}]}); os.replace(p, p + ".gone")
        self.assertEqual(r, (1, 0, 0)); q = m[1]["albedo"]["path"]
        self.assertEqual(Path(q).parent, self.d / "out"); self.assertEqual(Image.open(q).getpixel((0, 0)), (20, 0, 0))
        self.assertEqual(Path(doc["images"][0]["uri"]), Path(q))
    def test_builtins(self):
        b = str(self.d / "export"); f = lambda n: os.path.join(b, n + ".dds")
        m = [{"name": "wall", "albedo": {"path": f("$white")}}, {"name": "gfx_bloom", "albedo": {"path": f("$white")}},
             {"name": "k", "albedo": {"path": f("$black")}, "normal": {"path": f("$identitynormalmap")}}]
        r, _ = self.run_it(m); self.assertEqual(r, (0, 3, 0))
        g = [Image.open(x["albedo"]["path"]).getpixel((0, 0)) for x in m]
        self.assertEqual(g, [(235, 235, 235, 255), (255, 255, 255, 0), (10, 10, 10, 255)]); self.assertEqual(m[2]["normal"]["path"], f("$identitynormalmap"))
    def test_missing_is_told(self):
        r, _ = self.run_it([{"name": "x", "albedo": {"path": str(self.d / "no.png")}}]); self.assertEqual(r, (0, 0, 1)); self.assertIn("WARNING", self.log[-1])
    def test_module_is_the_staged_one(self): self.assertEqual(Path(Z.__file__).parent, H)
if __name__ == "__main__": unittest.main()
