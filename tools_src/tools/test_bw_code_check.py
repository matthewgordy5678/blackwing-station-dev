"""bw_code_check.py finds each kind of mistake in a made-up folder and finds none in the tools"""
import os
import tempfile
import unittest

import bw_code_check as C

A = '''import tkinter as tk
import helper as H


class Wizard(tk.Toplevel):
    def step(self):
        tk.Button(self, command=self.gone)
        self.other(1, 2)

    def other(self, a):
        return H.two(a) + H.missing


def top(x):
    y = x
    return "%s of %s" % (y,), nothing


def fine(q=None):
    import helper
    if hasattr(helper, "maybe"):
        helper.maybe()
    return H.two(1, b=2), "%d %%" % 3
'''


class T(unittest.TestCase):
    def test_finds(self):
        with tempfile.TemporaryDirectory() as d:
            for n, s in (('a.pyw', A), ('helper.py', 'def two(a, b=1):\n    return a + b\n'), ('b.py', 'def f():\n    return nothing + H\n\n\ndef g():\n    f(1)\n'), ('c.py', 'x = (\n')):
                with open(os.path.join(d, n), 'w') as f:
                    f.write(s)
            got = [(f, t) for f, _n, t in C.Check(d).found]
        self.assertEqual([t for f, t in got if f == 'a.pyw'], ['Wizard has no gone', 'Wizard.other gets 2 values and takes 1', 'helper has no missing', "the text has 2 places and gets 1 values: '%s of %s'"])
        self.assertEqual(sorted(t for f, t in got if f == 'b.py'), ['f gets 1 values and takes 0', 'the name H does not exist (in f)', 'the name nothing does not exist (in f)'])
        self.assertEqual(len([1 for f, _t in got if f == 'c.py']), 1)

    def test_the_tools_are_clean(self):
        c = C.Check()
        self.assertGreater(len(c.trees), 900)
        self.assertEqual(c.found, [])


if __name__ == '__main__':
    unittest.main()
