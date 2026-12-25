"""the recipe on a real level: only what it says changes, and what it must refuse it refuses. Reads finished files only, no game, no compiler.  py -3.12 -B test_own_level_recipe.py"""
import json, os, shutil, struct, sys, tempfile, unittest
sys.dont_write_bytecode = True; H = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [H, H + '/own_level']
import _place, bw_own_level as T, bw_own_level_check as C, one_script, recipe as R
SRC = os.path.join(os.path.dirname(_place.TOOLS), 'staged', 'own_levels_1224', 'live', 'factory').replace(os.sep, '/'); NAME = 'zm_bw_the_giant'
GSCC = 'I:/Blackwing_Work/own_levels_recipe_1224/ls_factory/work/k_zm_bw_the_giant.gscc'


@unittest.skipUnless(os.path.isdir(SRC) and os.path.isfile(GSCC), 'the finished level is not on this PC')
class Recipe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(dir=os.environ.get('BW_TEST_DIR')).replace(os.sep, '/'); cls.r = R.build(SRC, cls.d + '/new', NAME, GSCC)

    def test_passes_and_the_old_one_does_not(self):
        lib = C.reader(); self.assertTrue(C.check(self.d + '/new', lib)['faults']['light']); T.light(self.d + '/new', NAME, T.DAY)   # no light file = a white screen (12-24 17:50)
        self.assertEqual(C.check(self.d + '/new', lib)['verdict'], 'PASS')
        f = C.check(SRC, lib)['faults']
        for k in ('files', 'record', 'script', 'names'): self.assertTrue(f[k], k)

    def test_only_the_named_things_changed(self):
        self.assertEqual(self.r['srv_' + NAME]['parts'], [11, 7]); self.assertEqual(self.r['srv_' + NAME]['parts_changed'], {'gscobj': 1})
        self.assertEqual(self.r['ww_' + NAME]['parts_changed'], {}); self.assertEqual(self.r[NAME]['out'], {}); self.assertEqual(self.r[NAME]['names_back']['sky'], 7)

    def test_game_header_words_only(self):
        q = R.W.parse(open('%s/new/map/srv_%s.ff' % (self.d, NAME), 'rb').read()); w = [d for i, d in q['tafa'] if i == R.N.TAFA_WORDS]
        self.assertEqual(len(w), 1); self.assertEqual(w[0][4:20], R.N.LINKER_WORDS)

    def test_script_of_another_map_is_refused(self):
        b = bytearray(open(GSCC, 'rb').read()); at = b.find(R.fix_ns.MAIN); b[at + 8] ^= 1; p = self.d + '/bad.gscc'; open(p, 'wb').write(b)
        with self.assertRaises(SystemExit): R.build(SRC, self.d + '/bad', NAME, p)

    def test_a_folder_that_is_there_stays(self):
        with self.assertRaises(SystemExit): R.build(SRC, self.d + '/new', NAME, GSCC)

    def test_script_text(self):
        import re
        t = one_script.TEXT % dict(m=NAME, use='', call=''); code = re.sub(r'//.*|"[^"]*"', '', t)
        self.assertIn('#namespace %s;' % NAME, t); self.assertFalse(re.search(r'(?<![\w.])0(?![\w.])', code)); self.assertNotIn('return false', code); self.assertNotIn('mp_sat', t)


if __name__ == '__main__': unittest.main(verbosity=2)
