"""py -3.12 -B tools/test_bw_own_level_check.py   rules only, no game files needed"""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bw_own_level_check as C
GOOD = dict(C.RECORD, gametypes=' '.join(C.TYPES))


class Rules(unittest.TestCase):
    def test_record(self):
        self.assertEqual(C.record_faults(GOOD), [])
        self.assertEqual(len(C.record_faults(dict(GOOD, mapinfo_template='zm_sat_ruby'))), 1)
        self.assertEqual(len(C.record_faults(dict(GOOD, gametypes='zm_rb'))), 1)
        self.assertEqual(len(C.record_faults({})), 4)

    def test_script(self):
        self.assertEqual(C.script_faults([7], 7), [])
        self.assertEqual(len(C.script_faults([1, 2, 3, 4, 7], 7)), 1)
        self.assertEqual(len(C.script_faults([1, 2], 7)), 2)
        self.assertEqual(len(C.script_faults([8], 7)), 1)
        self.assertTrue(C.script_faults([], 7))

    def test_loader(self):
        self.assertEqual(C.loader_faults('z', []), ([], []))
        f, n = C.loader_faults('z', ["not the linker's server header words", 'hash'])
        self.assertEqual((f, len(n)), (['z: hash'], 1))

    def test_light(self):
        with tempfile.TemporaryDirectory() as d:
            f = lambda s: open(d + '/pbg_exposure.txt', 'w').write(s)
            self.assertEqual(len(C.light_faults(d)), 1)
            f("# evmin=1;evmin=8;evmax=8 # x;evcmp=0".replace(";", chr(10))); self.assertEqual(C.light_faults(d), [])
            f("evmin=9;evmax=8;evcmp=0".replace(";", chr(10))); self.assertEqual(len(C.light_faults(d)), 1)
            f("evmin=8;evmax=x".replace(";", chr(10))); self.assertEqual(len(C.light_faults(d)), 2)


if __name__ == '__main__': unittest.main()
