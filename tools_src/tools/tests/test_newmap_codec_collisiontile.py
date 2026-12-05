import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import bo7_collision_boxes as boxes
import newmap_codec_collisiontile as codec
from tests.test_bo7_collision_boxes import HEAD


class CollisionTileTests(unittest.TestCase):
    def test_unknown_bytes_are_refused(self):
        with self.assertRaises(NotImplementedError):
            codec.decode(bytes(1248))

    def test_nothing_is_not_a_tile(self):
        with self.assertRaises(NotImplementedError):
            codec.encode({})

    def test_boxes_there_and_back(self):
        data = codec.encode(boxes.tile(boxes.PIECES["stairs"], HEAD))
        self.assertEqual(codec.encode(codec.decode(data)), data)


if __name__ == "__main__":
    unittest.main()
