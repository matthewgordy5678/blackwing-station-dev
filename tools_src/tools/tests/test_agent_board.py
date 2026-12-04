"""agent_board.py: who gets a job, who takes over, and the message"""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agent_board as A


class Board(unittest.TestCase):
    def test_who(self):
        for t, a in (('rebuild the EXE and sync GitHub', 'Codex'), ('live test of the guns in BO7', 'Claude'), ('glass and smoke materials', 'Antigravity'),
                     ('translate the scripts of the boss', 'Kilo'), ('click yes in Windows', 'You'), ('something else', 'Codex')):
            self.assertEqual(A.who(t)[0][0], a, t)

    def test_out_and_message(self):
        j = A.load('nothing.json')
        q = A.add(j, 'live test of Kino', files='x.py', done_when='a photo')
        self.assertEqual((q['id'], A.now(j, q)), (1, 'Claude'))
        j['out'] = ['Claude']
        self.assertEqual(A.now(j, q), 'Codex')
        m = A.message(j, q)
        self.assertTrue('Claude is out of usage' in m and 'x.py' in m and 'a photo' in m)
        j['out'] = ['Claude', 'Codex']
        self.assertEqual(A.now(j, q), 'Antigravity')
        j['out'] = ['Antigravity', 'Claude', 'Codex']                      # nobody is left: it stays where it was
        self.assertEqual(A.now(j, q), 'Claude')

    def test_save_and_board(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'b.json')
            j = A.load(p)
            A.add(j, 'late', 'Codex', first=9)
            A.add(j, 'early', 'Codex', first=1)
            A.save(j, p)
            k = A.load(p)
            self.assertEqual([q['text'] for q in A.jobs(k, 'Codex')], ['early', 'late'])
            A.job(k, 2)['state'] = 'done'
            self.assertIn('## Done', A.board(k))
            self.assertRaises(ValueError, A.job, k, 7)
            self.assertRaises(ValueError, A.add, k, 'x', 'Nobody')

    def test_tries(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'e.json')
            A.note('Glass', 'a stock record', 'failed', 'run 1', p=p)
            self.assertEqual(len(A.tries('glass stock', p)), 1)
            self.assertEqual(A.tries('animation', p), [])
            self.assertRaises(ValueError, A.note, 'glass', 'x', 'great', p=p)


if __name__ == '__main__':
    unittest.main()
