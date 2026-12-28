"""the card and loading screen made beside the merge are taken once, and only when nothing changed"""
import json, os, sys, tempfile, unittest; from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock
sys.path[:0] = [p for p in os.environ.get('BW_TEST_TOOLS', '').split(os.pathsep) if p] + [str(Path(__file__).resolve().parents[1])]      # BW_TEST_TOOLS = try staged files
import bo3_own_map as M, own_map_pictures as Q


def good(r, to): os.makedirs(to, exist_ok=True); return {'card': 'c', 'loading': 'l'}
def bad(r, to): raise ValueError('no view')


def drawn(r, to):
    os.makedirs(to, exist_ok=True)
    for n in ('c.png', 'l.png', 'pictures_zm_test.json'): Path(to, n).write_text(r['title'])
    return {'card': 'c', 'loading': 'l'}


class T(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.sky = os.path.join(t.name, 'sky.png'); Path(self.sky).write_bytes(b'one')
        self.o = NS(map='zm_test', out=t.name, again=None); M.save(self.o, {'map': 'zm_test', 'title': 'T', 'sky': {'picture': self.sky}})
        for p in (mock.patch.object(M, 'ahead', lambda n: 2),): p.start(); self.addCleanup(p.stop)

    def merge(self, how):
        r = M.load(self.o)
        with mock.patch.object(M, 'pictures_of', how): r.update(M.early_pictures(self.o, r)())
        r['merged'] = {'a': 'b'}; M.save(self.o, r); return r

    def step(self, again=None):
        self.o.again = again
        with mock.patch.object(Q, 'make', side_effect=good) as m: M.step_pictures(self.o)
        r = M.load(self.o); self.assertNotIn('pictures_early', r); self.assertEqual(r['pictures'], {'card': 'c', 'loading': 'l'}); return m.call_count

    def test_taken_once(self): self.assertIn('pictures_early', self.merge(good)); self.assertEqual((self.step(), self.step()), (0, 1))
    def test_changed_sky(self): self.merge(good); Path(self.sky).write_bytes(b'another'); self.assertEqual(self.step(), 1)
    def test_changed_title(self): self.merge(good); r = M.load(self.o); r['title'] = 'N'; M.save(self.o, r); self.assertEqual(self.step(), 1)
    def test_asked_again(self): self.merge(good); self.assertEqual(self.step('pictures'), 1)
    def test_fault(self): self.assertNotIn('pictures', self.merge(bad)); self.assertEqual(self.step(), 1)
    def test_stop_between_merge_and_pictures(self):
        """the build stopped after the merge and goes on later: the pictures step is not done yet, so it looks whether they still fit"""
        self.merge(good); self.assertFalse(M.done(self.o, 'pictures')); r = M.load(self.o); r['title'] = 'N'; M.save(self.o, r)
        self.assertEqual(self.step(), 1); self.assertTrue(M.done(self.o, 'pictures'))

    def test_other_builder(self):
        self.merge(good); k = M.pictures_key(self.o, M.load(self.o)); real = os.stat
        def newer(p, *a, **q):
            s = real(p, *a, **q); return NS(st_size=s.st_size + 1, st_mtime_ns=s.st_mtime_ns, st_mode=s.st_mode) if str(p).endswith('bo3_map_room_to_ff.py') else s
        with mock.patch.object(M.os, 'stat', newer): self.assertNotEqual(k, M.pictures_key(self.o, M.load(self.o)))

    def test_only_the_build_puts_them_in_place(self):
        own = M.folder(self.o); seen = []
        r = M.load(self.o)
        with mock.patch.object(M, 'pictures_of', drawn):
            take = M.early_pictures(self.o, r); seen.append(os.path.exists(own + '/images')); got = take()
        self.assertEqual((seen, got['pictures']), ([False], {'card': 'c', 'loading': 'l'})); self.assertEqual(sorted(os.listdir(own + '/images')), ['c.png', 'l.png'])
        self.assertEqual(sorted(n for n in os.listdir(own) if n != 'images'), ['pictures_zm_test.json', 'recipe.json'])

    def test_merge_is_written_down_before_the_wait(self):
        import bo3_zone_merge as Z
        r = M.load(self.o); r.update(host='zm_x', pieces=[{'folder': f, 'ring': 0, 'tris': 1} for f in 'ab']); M.save(self.o, r)
        def killed(o, r):
            def take(): raise KeyboardInterrupt
            return take
        with mock.patch.object(M, 'shine'), mock.patch.object(M, 'ahead', lambda n: 1), mock.patch.object(Z, 'ff', lambda out, f: 5), mock.patch.object(Z, 'merge'), \
                mock.patch.object(M, 'early_pictures', killed), self.assertRaises(KeyboardInterrupt): M.step_merge(self.o)
        self.assertEqual(M.load(self.o)['merged'], {'a': 'bw_own_test_out', 'b': 'bw_own_test_out'})

    def test_there_already(self): self.merge(good); self.step(); r = M.load(self.o); self.assertEqual(M.early_pictures(self.o, r)(), {})


if __name__ == '__main__': unittest.main()
