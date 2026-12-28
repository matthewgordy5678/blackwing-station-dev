"""the light worked out by several processes is the light of one process, to the last bit"""
import os, subprocess, sys, unittest
from concurrent.futures.process import BrokenProcessPool
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.environ.get('BW_LIVE_TOOLS'):
    sys.path.insert(1, os.environ['BW_LIVE_TOOLS'])                              # a staged copy: the other tools are the live ones
import numpy as np
import bo3_map_light as L


SAID = []


def room(places=3000, rays=4):
    """a box without a lid, two lamps and a spot"""
    c = np.array([[x, y, z] for x in (0, 400) for y in (0, 400) for z in (0, 300)], float)
    f = [(0, 2, 6), (0, 6, 4), (0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6)]
    li = L.Light(None, (0, 0, 0), (400, 400, 300), rays, (.5, .6, .7), log=SAID.append, later=True)
    li.P = c[np.array(f)].astype(np.float32); li.C = np.linspace(.2, .8, 30).reshape(10, 3).astype(np.float32)
    n = np.cross(li.P[:, 1] - li.P[:, 0], li.P[:, 2] - li.P[:, 0]); li.A = np.linalg.norm(n, axis=1); li.N = n / li.A[:, None]
    li.L = np.array([[100, 100, 150, 0, 0, -1, 9e4, 8e4, 7e4, 500, -1, -1], [300, 250, 200, 0, 0, -1, 2e4, 5e4, 9e4, 300, -1, -1], [200, 200, 280, 0, 0, 1, 9e4, 9e4, 9e4, 600, .9, .5]], float)
    li.sc = L.Scene(li.P); g = np.random.default_rng(1)
    p = np.column_stack([g.uniform(5, 395, (places, 2)), np.full(places, .1)]); return li, p, np.tile([0., 0, 1], (places, 1))


def ask(team, split=True):
    with mock.patch.object(L, 'light_team', lambda work: team), mock.patch.object(L, 'SEAT_NAME', 'Local\\BwLightTest%d_%%d' % os.getpid()):
        li, p, n = room(); return li.at(p, n, split=split), li.rng.random()


class Team(unittest.TestCase):
    def test_same_bits(self):
        for split in (True, False):
            SAID.clear(); a, ra = ask(1, split); b, rb = ask(3, split)
            self.assertFalse([w for w in SAID if 'one process' in w])                                             # the helpers did it, no way out was taken
            self.assertGreater(float(a.max()), .01); self.assertEqual((a.dtype, a.shape, ra), (b.dtype, b.shape, rb)); self.assertEqual(a.tobytes(), b.tobytes())

    def test_no_processes(self):
        a, ra = ask(1)
        for fault in (BrokenProcessPool('gone'), MemoryError('full'), OSError('no more')):
            def broken(self, *k): self.rng.random(99); raise fault
            with mock.patch.object(L.Light, 'gather_team', broken): b, rb = ask(3)
            self.assertEqual((a.tobytes(), ra), (b.tobytes(), rb))

    def test_game_opened_halfway(self):
        SAID.clear(); a, ra = ask(1)
        with mock.patch.object(L, 'LOOK', -1):
            looks = iter([False, False, True])
            with mock.patch.object(L, 'game_open', lambda: next(looks)): b, rb = ask(2)
        self.assertEqual((a.tobytes(), ra), (b.tobytes(), rb)); self.assertRaises(StopIteration, next, looks); self.assertTrue([w for w in SAID if 'was opened' in w])     # it did look three times, then never again

    def test_seats_are_shared(self):
        name = 'Local\\BwSeatTest%d_%%d' % os.getpid()
        code = "import sys; sys.path[:0] = %r; import bo3_map_light as L, time; s = L.Seats(%d, sys.argv[1]); print(len(s.held), flush=True); time.sleep(60)"
        def other(n): return subprocess.Popen([sys.executable, '-c', code % ([os.path.dirname(L.__file__)] + [p for p in sys.path if p], n), name], stdout=subprocess.PIPE, text=True)
        a = other(4)
        try:
            self.assertEqual(a.stdout.readline().strip(), '4')
            with L.Seats(6, name) as n: self.assertEqual(n, 2)
        finally: a.kill(); a.wait(); a.stdout.close()
        with L.Seats(6, name) as n: self.assertEqual(n, 6)                                                          # an ended process keeps nothing
        with L.Seats(6, name) as n: self.assertEqual(n, 6)

    def test_who_gets_a_team(self):
        with mock.patch.object(L, 'game_open', lambda: False), mock.patch.object(os, 'cpu_count', lambda: 24), mock.patch.dict(os.environ):
            for ask_for, most in (('1', 1), (None, 1), ('x', 1), ('0', 6), ('3', 3), ('40', 6)):
                os.environ.pop('BW_MAP_LIGHT_TEAM', None)
                if ask_for: os.environ['BW_MAP_LIGHT_TEAM'] = ask_for
                self.assertIn(L.light_team(10**9), (1, most)); self.assertEqual(L.light_team(1000), 1)                 # 1 also when memory is short now
            os.environ['BW_MAP_LIGHT_TEAM'] = '0'
            with mock.patch.object(sys, 'frozen', True, create=True): self.assertEqual(L.light_team(10**9), 1)
            with mock.patch.object(L, 'game_open', lambda: True): self.assertEqual(L.light_team(10**9), 1)


if __name__ == '__main__':
    unittest.main()
