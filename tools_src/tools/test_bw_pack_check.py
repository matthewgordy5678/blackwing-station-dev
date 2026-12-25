"""Tests of the pack check and the field list. Reads two packs, changes copies in memory only.   py -3.12 -B test_bw_pack_check.py"""
import os
import struct
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "re")]
import bw_pack_check as B  # noqa: E402

PACK = os.environ.get("BW_TEST_PACK", B.GAME + "/kronos/mods/bw_ch_lego_vader/mod.ff")
try:
    import bo7_layouts as L
    LAY = L.Layouts()
except (ImportError, OSError):
    LAY = None


@unittest.skipUnless(os.path.isfile(PACK), "no test pack on this PC")
class Pack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw, cls.z, cls.uses, cls.refs = B.read(PACK)

    def test_good(self):
        self.assertEqual((self.z.error, self.refs), ("", []))
        self.assertTrue(self.z.of("xmodel"))
        self.assertEqual(B.words(PACK), "")

    def words(self, raw):
        with mock.patch.object(B, "read", lambda p, q=None: B.walk(raw)):
            return B.words("x")

    def test_lost_link(self):
        w = self.z.W
        a = next(a for a in self.z.assets if a["refs"])
        k = a["refs"][0]
        at = next(o for o in range(a["offset"], a["offset"] + a["size"] - 7) if struct.unpack_from("<Q", self.raw, o)[0] == k)
        bad = bytearray(self.raw)
        struct.pack_into("<Q", bad, at, k ^ 0x5A5A)
        _r, z, _u, refs = B.walk(bytes(bad))
        self.assertEqual([r[3] for r in refs], [k ^ 0x5A5A])
        self.assertIn("1 links", self.words(bytes(bad)))
        self.assertTrue(w)

    def test_cut(self):
        self.assertIn("stops in the middle", self.words(self.raw[:-1000]))

    def test_walker_is_put_back(self):
        f = B.I.Walker.ptr
        B.walk(self.raw)
        self.assertIs(B.I.Walker.ptr, f)

    def test_not_a_pack(self):
        self.assertEqual(B.words(os.path.abspath(__file__)), "")


@unittest.skipUnless(LAY, "x64-zt's field list is not on this PC")
class Names(unittest.TestCase):
    def test_hash(self):                                 # two names read out of BO7's own files
        self.assertEqual(B.name_hash("sat_pi_orion_mp"), 0x2720D4F99BDA9BF2)
        self.assertEqual(B.name_hash("ncs_wep_global"), 0x56B3A50CD85E5909)


class Fields(unittest.TestCase):
    def test_proof(self):
        ok, wrong = LAY.proof()
        self.assertEqual(wrong, [])
        self.assertGreater(ok, 1600)

    def test_known_places(self):
        self.assertEqual(LAY.types["WeaponCompleteDef"]["size"], 0x568)
        self.assertEqual(LAY.types["WeaponDef"]["size"], 0x1B38)
        d = {f["name"]: f["off"] for f in LAY.flat("WeaponDamageCommon")}
        self.assertEqual((d["minDamage"], d["damage"], d["minDamageRange"]), (0, 0x10, 0x24))

    def test_versions(self):
        rows = {r[0]: r[4] for r in L.compare(LAY)}
        for k in ("weapon", "xanim", "material", "attachment", "operatorskin", "soundbank"):
            self.assertEqual(rows[k], "MATCH", k)


if __name__ == "__main__":
    unittest.main()
