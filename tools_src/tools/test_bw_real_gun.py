"""py -3.12 -B test_bw_real_gun.py   (no game, no compiler)"""
import json, os, sys, tempfile, unittest
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bw_real_gun as R
G = dict(weapon='sat_ar_x_mp', base='sat_zm_ar_x', pack='sat_zm_ar_x_pack')


class T(unittest.TestCase):
    def test_list(self):
        g = R.look(dict(guns=[G]))['guns'][0]
        self.assertEqual((g['pack_top'], g['item'], g['explodes']), ('sat_zm_ar_x_pack', None, False))

    def test_refuses(self):
        for d in ({}, dict(guns=[]), dict(guns=[G, G]), dict(guns=[dict(G, weapon='sat_ar_x')]), dict(guns=[dict(G, base=None)]), dict(guns=[dict(G, item='a"b')]),
                  dict(guns=[G], box_percent=101), dict(guns=[G], box_percent=True), dict(guns=[G], mod='../x'), dict(guns=[dict(G, explodes=1)]), dict(guns=[dict(G, give='yes')]), dict(guns=[3]), dict(guns=[G] * 17),
                  dict(guns=[G], title='a\nb')):
            with self.assertRaises(R.Bad, msg=str(d)):
                R.look(d)

    def test_script(self):
        t = R.script(R.look(dict(guns=[dict(G, explodes=True, give=True, item='zm_x')], box_percent=7)))
        self.assertIn('bw_real_row("sat_ar_x_mp", "sat_zm_ar_x", "sat_zm_ar_x_pack", "sat_zm_ar_x_pack", "zm_x", 1, 1);', t)
        self.assertIn('"bw_real_box", 7', t); self.assertNotIn('@', t); self.assertEqual(t.count('{'), t.count('}'))

    def test_make(self):
        with tempfile.TemporaryDirectory() as d:
            def good(p, w):
                with open(d + '/c', 'wb') as f: f.write(b'x')
                return dict(ok=True, detail='fine', gscc=d + '/c')
            r = R.make(dict(guns=[G]), d + '/a', good)
            self.assertTrue(r['ok']); self.assertEqual(len(r['files']), 3)
            self.assertFalse(R.make(dict(guns=[G]), d + '/b', lambda p, w: dict(ok=False, detail='no'))['ok'])
            self.assertFalse(os.path.exists(d + '/b/mod/mod.json'))
            with self.assertRaises(R.Bad): R.make(dict(guns=[G]), d + '/a', good)


if __name__ == '__main__':
    unittest.main()
