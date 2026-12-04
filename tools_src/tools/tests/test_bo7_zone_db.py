"""test_bo7_zone_db.py - the list of BO7 game files, with a small made-up index. Writes only to a temp folder."""
import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bo7_zone_db as Z  # noqa: E402

CONTENT = [("common_zm.ff", [("crate_a", 0), ("wood_c", 2)]),
           ("zm_sat_firefly.ff", [("crate_a", 0), ("fence_b", 0)]),
           ("mp_test_tr.ff", [("pet_x", 0)])]


def index(path, break_it=False):
    pool, files, rows = b"", [], []

    def put(s):
        nonlocal pool
        o = len(pool)
        pool += s.encode()
        return o, len(s)
    import numpy as np
    for fn, items in CONTENT:
        f = np.zeros(1, Z.FILE)
        f["name"], f["len"] = put(fn)
        f["first"], f["n"] = len(rows), len(items)
        files.append(f.tobytes())
        for n, t in items:
            r = np.zeros(1, Z.ROW)
            r["name"], r["len"] = put(n)
            r["type"] = t
            rows.append(r.tobytes())
    head = bytearray(0x78)
    head[:4] = b"GWZI"
    struct.pack_into("<I", head, 4, 2)
    of = len(head)
    ow = of + 32 * len(files)
    oe = ow + 40 * len(rows)
    struct.pack_into("<5Q", head, 0x18, of, len(files), ow, len(rows) + (1 if break_it else 0), oe)
    struct.pack_into("<2Q", head, 0x68, oe, len(pool))
    with open(path, "wb") as fh:
        fh.write(bytes(head) + b"".join(files) + b"".join(rows) + pool)
    return path


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = os.path.join(self.tmp.name, "bo7_x.gwi")
        self.db = Z.ZoneDB(index(self.p))

    def tearDown(self):
        self.db = None
        self.tmp.cleanup()

    def test_where(self):
        self.assertEqual(self.db.where("crate_a"), [("model", "common_zm.ff"), ("model", "zm_sat_firefly.ff")])
        self.assertEqual(self.db.where("wood_c", "model"), [])

    def test_zone_and_find(self):
        self.assertEqual(self.db.zone("zm_sat_firefly"), {"zm_sat_firefly.ff": [("model", "crate_a"), ("model", "fence_b")]})
        self.assertEqual([n for _t, n, _z in self.db.find("pet")], ["pet_x"])
        self.assertEqual(self.db.find("pet", on_map="zm_sat_firefly"), [])

    def test_only_in_extra_file(self):
        self.assertEqual(self.db.only_in("mp_test_tr"), ["pet_x"])

    def test_loaded_on(self):
        self.assertTrue(Z.loaded_on("common_zm.ff", "zm_sat_ruby"))
        self.assertTrue(Z.loaded_on("zm_sat_ruby_area_tr.ff", "zm_sat_ruby"))
        self.assertFalse(Z.loaded_on("zm_sat_ruby.ff", "zm_sat_firefly"))

    def test_a_changed_format_is_refused(self):
        with self.assertRaises(RuntimeError):
            Z.ZoneDB(index(os.path.join(self.tmp.name, "bad.gwi"), True))


if __name__ == "__main__":
    unittest.main()
