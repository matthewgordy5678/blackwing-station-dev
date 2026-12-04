"""test_kronos_folder_check.py - finds clashes, wrong files and the picture limit, on a pretend kronos folder."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import kronos_folder_check as K  # noqa: E402
from PIL import Image  # noqa: E402


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.t)

    def put(self, rel, data):
        p = os.path.join(self.t, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if isinstance(data, bytes):
            with open(p, "wb") as fh:
                fh.write(data)
        else:
            Image.new("RGB", (4, 4), data).save(p)

    def bad(self, **k):
        return [t for s, t in K.scan(self.t, **k)["problems"] if s == "bad"]

    def test_clash(self):
        self.put("Assets/Images/a.png", (1, 2, 3))
        self.put("mods/m1/images/A.png", (1, 2, 3))                # same picture twice is fine
        self.assertEqual(self.bad(), [])
        self.put("mods/m2/images/a.png", (9, 9, 9))
        self.assertEqual(len(self.bad()), 1)
        self.put("mods.json", json.dumps({"enabled": {"m2": False}}).encode())      # a mod that is off does not count
        self.assertEqual(self.bad(), [])
        self.assertEqual(K.scan(self.t)["images"], 2)

    def test_hidden_name_clash(self):
        self.put("Assets/Images/c_zmb_reveal_cloudy_tile.png", (1, 1, 1))
        self.put("mods/m/images/bwt_n40hkaenqzcabnzg.png", (2, 2, 2))              # other name, same BO7 picture
        self.assertEqual(len(self.bad()), 1)

    def test_sounds(self):
        self.put("Assets/Audio/x/hash_0123456789abcdef.ogg", b"OggS1")
        self.put("Assets/Audio/y/0123456789ABCDEF.ogg", b"OggS2")
        self.put("Assets/Audio/z.wav", b"RIFF")
        self.put("Assets/Audio/q.ogg", b"RIFF")
        self.assertEqual(len(self.bad(what=("audio",))), 3)
        self.assertEqual(self.bad(what=("images",)), [])

    def test_wrong_files_and_folders(self):
        self.put("Assets/Images/a.jpg", b"x")
        self.put("Assets/Images/b.png", b"not a png")
        self.put("Assets/MapEnts/x.txt", b"x")
        r = K.scan(self.t)
        self.assertEqual([s for s, _t in r["problems"]].count("bad"), 2)
        self.assertIn("never reads it", K.text(r))

    def test_limit(self):
        self.put("Assets/Images/a.png", (1, 1, 1))
        old, K.CAP = K.CAP, 0
        try:
            self.assertTrue(any("missing in the game" in t for t in self.bad()))
        finally:
            K.CAP = old


if __name__ == "__main__":
    unittest.main()
