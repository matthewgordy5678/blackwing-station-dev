"""py -3.12 -B own_level/test_sun.py   on a finished level (reads only, writes into a temporary folder)"""
import os, shutil, sys, tempfile, unittest
H = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [H, os.path.dirname(H)]; sys.dont_write_bytecode = True
import sun as S, level_light as LL, bw_own_level as T
F = 'I:/Blackwing_Work/own_levels_recipe_1224/factory'; N = 'zm_bw_the_giant'


@unittest.skipUnless(os.path.isdir(F), 'the finished level is not on this PC')
class Sun(unittest.TestCase):
    def test_light(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get('BW_TEST_DIR')) as d:
            shutil.copytree(F, d + '/level'); shutil.copyfile('%s_studio_sun/%s.ff' % (F, N), '%s/level/map/%s.ff' % (d, N)); T.light(d + '/level', N, 'night'); p = '%s/level/map/%s.ff' % (d, N)
            self.assertAlmostEqual(S.read(*S.R.opened(p)[2:])['strength'], .72, 5); b = open(p, 'rb').read()
            T.light(d + '/level', N, 'plain'); self.assertEqual(open(p, 'rb').read(), b)      # a level with a sun of its own keeps it
            v = LL.show(bytes(S.R.opened(p)[2]), S.R.opened(p)[3]); self.assertEqual((v['sky'], [round(x, 2) for x in v['points']]), (0, [2.66, 3.06, 3.69]))      # the light of Nacht b21b
            import bw_own_level_check as C
            self.assertEqual(C.check(d + '/level', C.reader())['verdict'], 'PASS')
            for bad in ((0, (1, 1, 1)), (1, (1, 1)), (1, (0, 0, 0)), (1, (2, 1, 1))):
                with self.assertRaises(SystemExit): S.change(p, d + '/no.ff', *bad)
            with self.assertRaises(SystemExit): S.change(p, p, 1, (1, 1, 1))


if __name__ == '__main__':
    unittest.main()
