"""The tab "In the hands": py -3.12 -m unittest tools/tests/test_gun_hands_tab.py   (own small folder, no game file)"""
import json, os, sys, tempfile, time, unittest
from unittest.mock import Mock, patch
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gun_hands_tab as T


class Tab(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.w = self.t.name
        [os.makedirs(self.w + x) for x in ('/pic', '/out', '/sc')]
        json.dump({'ak74u': dict(name='AK-74u', faults=[]), 'kard': dict(name='Kard', faults=[['loose', 'a loose piece floats 2 inches from it']])}, open(self.w + '/looks.json', 'w'))
        json.dump({'ak74u': dict(at=[0, 0, 0], palm=.7), 'kard': dict(at=[0, 0, 0], palm=15.)}, open(self.w + '/third.json', 'w'))

    def tearDown(self):
        self.t.cleanup()

    def test_rows(self):
        r = {x['key']: x for x in T.rows(self.w)}
        self.assertEqual(r['ak74u']['faults'], [])
        self.assertEqual(len(r['kard']['faults']), 2)
        self.assertEqual(T.rows(self.w + '/not_there'), [])
        r = T.rows(self.w + '/not_there', {'kard': 'kard'})          # a new PC: the weapon is there before its first picture
        self.assertEqual([x['key'] for x in r], ['kard'])

    def test_draw_retries_after_folder_error(self):
        tab = Mock(busy=False, cur='kard', work=self.w + '/looks.json',
                   data={'kard': {'name': 'Kard'}})
        with patch.object(T.threading, 'Thread') as worker:
            T.HandsTab.redraw(tab)
            self.assertFalse(tab.busy)
            tab.again.state.assert_not_called()
            worker.assert_not_called()
            self.assertIn('looks.json', tab.words.configure.call_args.kwargs['text'])
            tab.work = self.w
            T.HandsTab.redraw(tab)
            worker.return_value.start.assert_called_once()

    def test_window(self):
        import tkinter as tk
        root = tk.Tk()
        root.geometry('1100x650')
        try:
            t = T.HandsTab(root, self.w, {})
            t.pack(fill='both', expand=True)
            root.update()
            self.assertEqual(len(t.tree.get_children()), 2)
            t.show.set(T.SHOW[1])
            self.assertEqual(t.tree.get_children(), ('kard',))
            t.show.set(T.SHOW[0])
            t.tree.selection_set('ak74u')
            root.update()
            self.assertIn('Nothing looks wrong', t.words.cget('text'))
            t.redraw()                                      # the real thing: draws one weapon into the test folder
            end = time.time() + 100
            while t.busy and time.time() < end:
                root.update()
                time.sleep(.05)
            self.assertFalse(t.busy)
            self.assertNotIn('stopped', t.words.cget('text'))
            self.assertTrue(t.data['ak74u']['eye'] and t.data['ak74u']['out'])
            t.side.set('out')
            t.draw()
            self.assertIsNotNone(t.img)
        finally:
            root.destroy()


if __name__ == '__main__':
    unittest.main()
