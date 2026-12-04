"""Tests for shared offline map codec helpers and Part 2 codec imports."""
import importlib
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import newmap_codec_com_map as com_map


class OpaqueBlockCodecTests(unittest.TestCase):
    def test_pack_unpack_is_lossless_for_word_and_tail_lengths(self):
        for size in (0, 1, 3, 4, 5, 7, 8, 31, 32, 33):
            with self.subTest(size=size):
                blob = bytes((i * 37 + 11) % 256 for i in range(size))
                packed = com_map._pack_words(blob)
                self.assertEqual(com_map._unpack_words(packed), blob)
                self.assertEqual(packed["byte_length"], size)

    def test_unpack_rejects_wrong_schema_and_length(self):
        with self.assertRaises(ValueError):
            com_map._unpack_words({"words": []})
        with self.assertRaises(ValueError):
            com_map._unpack_words({"u32le": [1], "tail_bytes": [], "byte_length": 3})

    def test_part_two_codecs_import_without_claiming_format_understood(self):
        for module_name in ("newmap_codec_map_ents", "newmap_codec_map_fx_objects", "newmap_codec_fx_map"):
            with self.subTest(module=module_name):
                module = importlib.import_module(module_name)
                self.assertTrue(callable(module.decode))
                self.assertTrue(callable(module.encode))
                self.assertIn("opaque/raw", module.__doc__)


if __name__ == "__main__":
    unittest.main()
