"""12-23: a wide door is offered along its whole width: the rule goes into a script once, and the check follows what the script can do."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from map_port import gate, gsc  # noqa: E402

LOOP = 'f()\n{\n' + gsc.SQUARE + '                    if (level.bw_kib_hq < level.bw_kib_hd)\n                    {\n                    }\n}\n'


class Rule(unittest.TestCase):
    def test_goes_in_once(self):
        a = gsc.wide_doors(LOOP)
        self.assertTrue(gsc.has_wide(a)); self.assertFalse(gsc.has_wide(LOOP))
        self.assertEqual(a, gsc.wide_doors(a)); self.assertEqual(a.count('{'), a.count('}'))

    def test_keeps_line_ends(self):
        a = gsc.wide_doors(LOOP.replace('\n', '\r\n'))
        self.assertTrue(gsc.has_wide(a)); self.assertNotIn('\n', a.replace('\r\n', ''))

    def test_other_engine_stays(self):
        self.assertEqual(gsc.wide_doors('f()\n{\n}\n'), 'f()\n{\n}\n'); self.assertEqual(gsc.wide_doors(LOOP + LOOP), LOOP + LOOP)

    def test_template_has_it(self):
        with open(os.path.join(os.path.dirname(gate.__file__), '..', 'own_map', 'engine.gsc'), encoding='utf-8') as f:
            self.assertTrue(gsc.has_wide(f.read()))

    def test_no_written_zero(self):
        self.assertEqual(gsc.no_zero(gsc.wide_doors(LOOP))[1], [])


if __name__ == '__main__':
    unittest.main()
