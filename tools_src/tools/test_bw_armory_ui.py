"""Tests of the Armory pages on a small fake game folder. The window opens on a Windows desktop of its own that nobody sees; nothing is installed or built.
   py -3.12 -B test_bw_armory_ui.py"""
import ctypes
import json
import os
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def unseen():
    """this thread's windows go to a desktop nobody looks at. Before the first window. -> True when that worked"""
    if os.name != 'nt':
        return False
    u = ctypes.WinDLL('user32')
    u.CreateDesktopW.restype = ctypes.c_void_p
    u.CreateDesktopW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
    u.SetThreadDesktop.argtypes = [ctypes.c_void_p]
    h = u.CreateDesktopW('bw_armory_test', None, None, 0, 0x01FF, None)
    return bool(h and u.SetThreadDesktop(h))


UNSEEN = unseen()
import bw_armory_core as A  # noqa: E402
import kronos_merge_core as K  # noqa: E402
import test_bw_armory_core as F  # noqa: E402


@unittest.skipUnless(UNSEEN, 'needs a desktop nobody sees')
class Pages(unittest.TestCase):
    def setUp(self):
        self.f = F.T('test_the_real_state')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        import bw_ui
        bw_ui.install()
        import tkinter as tk
        import bw_armory_ui as P
        self.P, self.said, self.answer, self.jobs = P, [], [], []

        def dialog(_parent, title, text, buttons=(('ok', 'OK', 'primary'),), icon=None, cancel=None, **_k):
            self.said.append((title, str(text), [b[0] for b in buttons]))
            return self.answer.pop(0) if self.answer else cancel

        def job(args, _built, _log=print):
            self.jobs.append(args)
            if isinstance(self.job, Exception):
                raise self.job
            return self.job
        for m in (mock.patch.object(P.U, 'dialog', dialog), mock.patch.object(P.U, 'bo7_running', lambda: False), mock.patch.object(A, 'guns_job', job)):
            m.start()
            self.addCleanup(m.stop)
        self.job = []
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.geometry('1180x800')
        self.tool = P.WeaponTool(self.root, lambda parent: None, armory=self.f.a)
        self.wait()
        self.page = self.tool.pages['armory']

    def wait(self):
        end, quiet = time.time() + 60, 0
        while time.time() < end and quiet < 12:
            self.root.update()
            quiet = 0 if self.tool.work.busy or not self.tool.work.back.empty() else quiet + 1
            time.sleep(.02)

    def card(self, k):
        c = self.page.card(self.tool.armory.guns[k])
        return c, {b['id']: b for b in c['buttons']}

    def again(self):
        self.page.load()
        self.wait()

    def test_cards(self):
        c, b = self.card('aa')
        self.assertEqual((c['pill'][0], b['update']['on']), ('In your game', False))
        self.assertIn('4 of 6 maps', c['sub'])
        self.assertIn('no other finished pack', b['update']['tip'])
        c, b = self.card('my_gun')
        self.assertIn('no sound yet', c['sub'])
        self.assertTrue(b['install']['on'])
        c, b = self.card('raw_gun')
        self.assertIn('no hands yet', c['sub'])
        self.assertIn('build', b)

    def test_effects_and_double_names_on_the_card(self):
        F.put(self.f.mods, F.pack('bw_own_theater_guns', {'aa': 100, 'aa2': 50}, A.GUN_MAPS))
        F.put(self.f.mods, F.pack('bw_own_theater_guns2', {'cc': 300}, A.GUN_MAPS, fx=True))
        F.put(self.f.built, F.pack('bw_guns_rifles', {'bb': 5, 'aa': 5}))
        self.again()
        c, b = self.card('aa')
        self.assertEqual((c['pill'][0], b['install']['text']), ('Effects missing', 'Add effects'))
        c, b = self.card('bb')
        self.assertEqual((c['pill'][0], b['install']['on']), ('Needs a small pack', False))
        self.answer = ['yes']
        self.page.act('aa', 'install')
        self.wait()
        self.assertIn('bw_own_theater_guns2', self.said[-1][1])
        self.assertEqual(self.card('aa')[0]['pill'][0], 'In your game')

    def test_install_question_names_the_maps(self):
        self.page.act('my_gun', 'install')
        title, text, _b = self.said[-1]
        for w in ('Ashes of the Damned, Astra Malorum', 'at most', 'no sound yet', 'darker'):
            self.assertIn(w, text)
        self.assertEqual(self.f.tree(), self.f.before, 'Not now changes nothing')

    def test_view(self):
        g = self.tool.armory.guns
        self.page.view(g['aa'])
        self.assertIn('Not on Kowakujo and Totenreich.', self.said[-1][1])
        self.job, self.answer = {'pack': None, 'built': [], 'left_out': {}, 'waiting': [], 'no_hands': []}, ['build']
        self.page.view(g['raw_gun'])
        self.assertIn('Press Build', self.said[-1][1])
        self.assertNotIn('Convert first', self.said[-1][1])
        self.assertEqual(self.said[-1][2], ['build', 'close'])
        self.wait()
        self.assertEqual(self.jobs, [['build', 'raw_gun']])
        self.assertEqual(self.said[-1][0], 'Already built')

    def test_nothing_was_built_says_so(self):
        for job, words in (({'left_out': {}, 'waiting': ['my_gun']}, 'Still without a pack: My "Gun".'), ({'left_out': {'my_gun': 'the linker does not take it'}, 'waiting': []}, 'My "Gun" was left out: the linker does not take it')):
            self.job = {'pack': None, 'built': [], 'no_hands': [], **job}
            self.tool.build(None, lambda: None)
            self.wait()
            title, text, _b = self.said[-1]
            self.assertEqual(title, 'Nothing was built')
            self.assertTrue(text.startswith('No pack was built.'), text)
            self.assertIn(words, text)
            self.assertNotIn('finished already', text)
            self.assertNotIn('sound', text)
        self.job = {'pack': 'bw_own_guns_1', 'built': [], 'no_hands': [], 'left_out': {}, 'waiting': ['raw_gun']}
        self.tool.build('my_gun', lambda: None)
        self.wait()
        self.assertEqual(self.said[-1][0], 'Already built')
        self.assertIn('the pack was finished already', self.said[-1][1])

    def test_a_newer_pack_that_cannot_go_in(self):
        M, f = A.GUN_MAPS, self.f
        F.put(f.mods, {**F.pack('bw_own_theater_guns', {'aa': 100, 'aa2': 50}, M), **F.pack('bw_own_theater_guns2', {'cc': 300}, M, fx=True)})
        f.newer('bw_own_theater_guns', F.pack('bw_own_theater_guns', {'aa': 8_099_999, 'aa2': 50}, body='new'))
        self.again()
        c, b = self.card('aa')
        self.assertEqual((c['pill'][0], b['install']['text'], b['install'].get('on', True)), ('Effects missing', 'Add effects', True))
        self.page.view(self.tool.armory.guns['aa'])
        self.assertIn('is too big for the maps', self.said[-1][1])
        self.assertEqual(self.said[-1][2], ['install', 'close'])
        self.answer = ['yes']
        self.page.act('aa', 'install')
        self.wait()
        c, b = self.card('aa')
        self.assertEqual((c['pill'][0], b['update']['on']), ('In your game', False))
        self.assertIn('is too big for the maps', b['update']['tip'])
        self.assertNotIn('newest', b['update']['tip'])
        self.page.view(self.tool.armory.guns['aa'])
        self.assertIn('is too big for the maps', self.said[-1][1])

    def test_convert_the_same_gun_again(self):
        self.tool.shell.show('convert')
        self.wait()
        p, asked = self.tool.pages['convert'], []
        with mock.patch.object(self.tool, 'build', lambda k, after: asked.append(k)):
            self.job, self.answer = ['raw_gun'], ['yes']
            p.go('C:/x/raw gun', 'raw gun')
            self.wait()
            self.assertEqual(asked, ['raw_gun'], 'the build is for this gun, so it gives its reason')
            self.job = []
            p.go('ak74u', 'ak74u')
            self.wait()
        self.assertEqual((asked, self.said[-1][0]), (['raw_gun'], 'Nothing to convert'))

    def test_built_is_only_said_when_it_was(self):
        self.job = {'pack': 'bw_own_guns_2', 'built': ['bw_own_guns_2'], 'left_out': {'my_gun': 'the linker does not take it'}, 'waiting': [], 'no_hands': ['raw_gun']}
        self.tool.build('raw_gun', lambda: None)
        self.wait()
        self.assertEqual(self.said[-1][0], 'Built')
        self.assertIn('no hands yet', self.said[-1][1])
        self.assertIn('My "Gun" was left out: the linker does not take it', self.said[-1][1])
        self.job = A.Stop('Nothing was built. Your permission to build ended on 24 December 2026, 12:30. Only you can renew it.')
        self.tool.build('raw_gun', lambda: None)
        self.wait()
        self.assertEqual(self.said[-1][0], 'The pack was not built')
        self.assertIn('24 December', self.said[-1][1])

    def test_show_gun_empties_the_search(self):
        self.page.box.e.insert(0, 'x')
        self.page.search('gun aa')
        self.wait()
        self.assertNotIn('dd', self.page.rack.pos)
        self.tool.show_gun('dd')
        self.wait()
        self.assertIn('dd', self.page.rack.pos)
        self.assertEqual((self.page.find, self.page.box.get(), self.page.box.e.get()), ('', '', 'Search guns'))

    def test_tidy(self):
        self.assertIn('press Tidy class page', self.page.rack.head.s)
        self.answer = ['yes']
        self.page.tidy()
        self.wait()
        self.assertIn('3 guns', self.said[-1][1])
        self.assertEqual(self.tool.armory.untidy(), {})
        self.assertNotIn('press Tidy', self.page.rack.head.s)
        self.tool.shell.show('history')
        self.root.update()

    def test_the_last_gun_of_a_theater_pack_asks(self):
        self.answer = ['yes', 'yes']
        self.page.act('cc', 'install')
        self.wait()
        self.page.act('cc', 'remove')
        self.wait()
        self.assertEqual(self.said[-1][0], 'Switch the pack off too?')
        self.assertTrue(self.tool.armory.game.on('bw_own_theater_guns2'), 'no answer = it stays on')

    def test_settings_shows_the_date(self):
        with mock.patch.object(A, 'permission', lambda: (False, 'Your permission to build ended on 24 December 2026, 12:30.')):
            self.tool.shell.show('settings')
            self.wait()
        out = []

        def walk(w):
            for c in w.winfo_children():
                try:
                    out.append(str(c.cget('text')))
                except Exception:  # noqa: BLE001
                    pass
                walk(c)
        walk(self.root)
        self.assertIn('Your permission to build ended on 24 December 2026, 12:30.', out)


if __name__ == '__main__':
    unittest.main()
