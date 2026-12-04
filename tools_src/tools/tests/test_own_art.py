"""test_own_art.py - the offline picture maker and the own-art verdict. Temp files only."""
import os
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import own_art_pictures as O  # noqa: E402
import test_everything_core as T  # noqa: E402

MODEL = """MODEL
VERSION 6
NUMBONES 1
BONE 0 -1 "tag_origin"

BONE 0
OFFSET 0, 0, 0
SCALE 1, 1, 1

NUMVERTS 3
VERT 0
OFFSET 0.0, -10.0, 0.0
BONES 1
BONE 0 1.0

VERT 1
OFFSET 0.0, 10.0, 0.0
BONES 1
BONE 0 1.0

VERT 2
OFFSET 0.0, 0.0, 20.0
BONES 1
BONE 0 1.0

NUMFACES 1
TRI 0 0 0 0
VERT 0
NORMAL 1 0 0
COLOR 1 1 1 1
UV 1 0.1 0.1
VERT 1
NORMAL 1 0 0
COLOR 1 1 1 1
UV 1 0.9 0.1
VERT 2
NORMAL 1 0 0
COLOR 1 1 1 1
UV 1 0.5 0.9

NUMMATERIALS 1
MATERIAL 0 "red" "Lambert" "red_c.png"
"""


class OwnArt(unittest.TestCase):
    def test_pictures(self):
        with tempfile.TemporaryDirectory() as d:
            Image.new("RGB", (8, 8), (255, 0, 0)).save(os.path.join(d, "red_c.png"))
            m = os.path.join(d, "m.xmodel_export")
            with open(m, "w") as fh:
                fh.write(MODEL)
            r = O.make(m, "t", os.path.join(d, "out"), views=4, size=64, roots=[d])
            self.assertEqual((r["triangles"], r["textures"], len(r["files"])), (1, 1, 4))
            front = np.asarray(Image.open(r["files"][0]))
            side = np.asarray(Image.open(r["files"][1]))
            self.assertGreater((front[:, :, 3] > 200).sum(), 4 * (side[:, :, 3] > 200).sum())     # a flat triangle is thin from the side
            px = front[front[:, :, 3] > 250]
            self.assertTrue((px[:, 0] > 100).all() and (px[:, 1] < 10).all())
            self.assertEqual(front[0, 0, 3], 0)                                                    # see-through background

    def test_verdict_never_green(self):
        self.assertEqual(T.ownart_verdict("blackwing status: bw_oa_st = PLACED 2 pictures, icons 1 2")[0], T.YELLOW)
        self.assertEqual(T.ownart_verdict("")[0], T.RED)


if __name__ == "__main__":
    unittest.main()
