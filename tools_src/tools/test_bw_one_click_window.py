"""Tests of the One-Click Map window and the mission parts of bw_ui.py. The windows open on an invisible Windows desktop, nothing pops up.
Run: py -3.12 -B -X utf8 test_bw_one_click_window.py"""
import ctypes
import os
import sys
import threading
import time
import tkinter as tk
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bw_ui as U  # noqa: E402


def invisible():
    if os.name != "nt":
        return
    u = ctypes.WinDLL("user32")
    u.CreateDesktopW.restype = ctypes.c_void_p
    u.CreateDesktopW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
    u.SetThreadDesktop.argtypes = [ctypes.c_void_p]
    h = u.CreateDesktopW("bw_oc_window_test", None, None, 0, 0x01FF, None)
    if not h or not u.SetThreadDesktop(h):
        raise unittest.SkipTest("no invisible desktop here")


class Mission(unittest.TestCase):
    """the parts for the porting windows, and the One-Click Map window on made-up maps (no map tool runs, no game is read)"""

    @classmethod
    def setUpClass(cls):
        invisible()
        U.install()

    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()

    def tearDown(self):
        self.root.destroy()

    def test_plan_is_the_same_for_one_name(self):
        a, b, c = U.holo_plan(120, 60, 'kino'), U.holo_plan(120, 60, 'kino'), U.holo_plan(120, 60, 'nacht')
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        for w, h in ((60, 40), (236, 86), (400, 200)):
            for n in range(25):
                self.assertTrue(U.holo_plan(w, h, 'm%d' % n).startswith(b'\x89PNG'))

    def test_steps(self):
        t = U.StepTrack(self.root, [('a', 'One'), ('b', 'Two')])
        t.set('a', 'ok', 'fine')
        t.set('b', 'nonsense')
        self.assertEqual((t.done(), t.state['b'][0]), (1, 'wait'))
        t.reset()
        self.assertEqual(t.done(), 0)

    def test_hero_off_does_nothing(self):
        got = []
        h = U.Hero(self.root, 'Go', command=lambda: got.append(1), on=False)
        h._go()
        self.assertEqual(got, [])
        h.set(on=True)
        h._go()
        self.assertEqual(got, [1])

    def window(self, *more):
        import importlib.machinery
        import importlib.util
        p = os.path.join(os.path.dirname(os.path.abspath(U.__file__)), 'bw_one_click.pyw')
        ld = importlib.machinery.SourceFileLoader('oc_window_test', p)
        m = importlib.util.module_from_spec(importlib.util.spec_from_loader('oc_window_test', ld))
        ld.exec_module(m)
        row = lambda n, t, way, st: {'map': n, 'title': t, 'way': way, 'state': st, 'packs': []}
        maps = [row('zm_a', 'Map A', 'new', 'out of BO3, not converted'), row('zm_b', 'Map B', 'known', 'in Kronos')] + [row(*q) for q in more]
        for obj, name, value in ((m.pipeline, 'catalog', lambda E: maps), (m.lookalike, 'catalog', lambda E, more='': []), (m.install, 'last', lambda E, n: None)):
            q = mock.patch.object(obj, name, value)
            q.start()
            self.addCleanup(q.stop)
        a = m.App(self.root)
        self.until(lambda: a.maps and not a.busy)
        return m, a

    def until(self, ok, secs=10):
        end = time.time() + secs
        while not ok():
            self.assertLess(time.time(), end, 'the window did not get there')
            self.root.update()
            time.sleep(.01)

    def test_map_window(self):
        m, a = self.window()
        self.assertFalse(a.hero.on)                                         # no map picked: the big button does nothing
        a.tile('zm_a', 'open')
        self.assertTrue(a.hero.on)
        self.assertEqual((a.shell.key, str(a.b_sel.cget('state'))), ('mission', 'disabled'))
        a.tile('zm_b', 'open')
        self.assertEqual(str(a.b_sel.cget('state')), 'normal')
        go, asked = threading.Event(), []

        def run(E, name, log, confirm, runner=None):
            asked.append((name, confirm))
            runner.step_cb('pc', 'ok', 'fine')
            go.wait(10)
            return {'state': 'package ready', 'way': 'new', 'title': 'Map B', 'facts': {'package': 'P'}}
        with mock.patch.object(m.pipeline, 'run', run):
            a.only.set(True)
            a.start()
            self.until(lambda: a.track.done() == 1)
            self.assertFalse(a.hero.on)
            a.tile('zm_a', 'open')                                          # another tile while a map is being made
            self.assertEqual(a.map, 'zm_b')
            go.set()
            self.until(lambda: not a.busy and a.result[0])
            self.until(lambda: not a.busy)
        self.assertEqual(asked, [('zm_b', None)])                           # "only the package": nobody can be asked, so nothing is installed
        self.assertEqual(a.shell.console.text, a.result[0])                 # the result stays readable after the list was read again
        self.assertIn('package is ready', a.result[0])
        self.assertEqual(a.track.done(), 1)

    def test_extinction_choice(self):
        m, a = self.window(('mp_alien_x', 'X', 'new', 'multiplayer map'), ('mp_y', 'Y', 'new', 'multiplayer map'))
        got = []

        def run(E, name, log, confirm, runner=None, mode=None):
            got.append((name, mode))
            return {'state': 'package ready', 'way': 'new', 'title': 'X', 'facts': {'package': 'P'}}
        a.only.set(True)
        with mock.patch.object(m.pipeline, 'run', run):
            for key, tick, can in (('mp_alien_x', False, 'normal'), ('mp_alien_x', True, 'normal'), ('mp_y', True, 'disabled'), ('zm_a', True, 'disabled')):
                a.tile(key, 'open')
                self.assertEqual(str(a.c_plain.cget('state')), can)
                a.plain.set(tick)
                a.start()
                self.until(lambda: not a.busy)
        self.assertEqual(got, [('mp_alien_x', 'preserve'), ('mp_alien_x', 'zombies'), ('mp_y', None), ('zm_a', None)])

    def test_map_list_that_stops(self):
        m, a = self.window()
        with mock.patch.object(m.pipeline, 'catalog', mock.Mock(side_effect=m.env.Stop('half a map'))):
            a.reload()
            self.until(lambda: not a.busy)
        self.assertIn('half a map', a.rack.empty)


if __name__ == "__main__":
    unittest.main(verbosity=1)
