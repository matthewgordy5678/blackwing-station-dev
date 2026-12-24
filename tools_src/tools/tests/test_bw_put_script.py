"""bw_put_script.put (12-22): backup, pack, and back again when packing fails. Run: py -3.12 -B tools/tests/test_bw_put_script.py"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bw_put_script as P  # noqa: E402


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="bw_put_")
        self.live = os.path.join(self.d, "k", "mods", "blackwing_menu", "gsc_src", "a.gsc")
        self.new = self.file("new.gsc", "new")
        self.real = P.BUNDLER, P.game_open
        P.game_open = lambda: False

    def tearDown(self):
        P.BUNDLER, P.game_open = self.real

    def file(self, name, text):
        p = os.path.join(self.d, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)
        return p

    def put(self, code):
        P.BUNDLER = self.file("bundler.py", "print('said this')\nraise SystemExit(%d)" % code)
        return P.put(self.new, "a.gsc", "t", lambda s: None, os.path.join(self.d, "k"), os.path.join(self.d, "b"))

    def read(self):
        with open(self.live, encoding="utf-8") as fh:
            return fh.read()

    def test_good_bad_and_open(self):
        self.assertFalse(self.put(1)[0])
        self.assertFalse(os.path.exists(self.live))                 # it was new: gone again
        self.assertTrue(self.put(0)[0])
        self.assertEqual(self.read(), "new")
        self.file("k/mods/blackwing_menu/gsc_src/a.gsc", "old")
        ok, said = self.put(3)
        self.assertFalse(ok)
        self.assertIn("said this", said)
        self.assertEqual(self.read(), "old")
        # undo knows only a write whose script is still in the mod
        find = lambda: P.last_write(self.live, "a.gsc", os.path.join(self.d, "b"))
        self.assertIn("changed by something else", find()[1])       # "old" was put there by hand
        self.assertTrue(self.put(0)[0])
        d = find()[0]
        with open(os.path.join(d, "a.gsc"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "old")
        self.file("k/mods/blackwing_menu/gsc_src/a.gsc", "newer work")
        self.assertIsNone(find()[0])
        self.file("k/mods/blackwing_menu/gsc_src/a.gsc", "new")
        P.undone(d)
        self.assertNotEqual(find()[0], d)
        self.file("k/mods/blackwing_menu/gsc_src/a.gsc", "old")
        P.game_open = lambda: True
        self.assertIn("Close BO7", self.put(0)[1])
        self.assertEqual(self.read(), "old")


    def test_two_writers_take_turns(self):
        """the second one waits until the first one is done, so its backup holds the first one's finished work"""
        import threading
        self.file("k/mods/blackwing_menu/gsc_src/a.gsc", "old")
        P.BUNDLER = self.file("bundler.py", "import time; time.sleep(1.5)")
        other, said, out = self.file("other.gsc", "other"), [], []
        go = lambda src, tag: out.append(P.put(src, "a.gsc", tag, said.append, os.path.join(self.d, "k"), os.path.join(self.d, "b")))
        ts = [threading.Thread(target=go, args=a) for a in ((self.new, "one"), (other, "two"))]
        ts[0].start(); P.time.sleep(.5); ts[1].start()
        [t.join() for t in ts]
        self.assertEqual([o[0] for o in out], [True, True]); self.assertTrue([s for s in said if s.startswith("Waiting: another tool")])
        self.assertEqual(self.read(), "other")
        d = [x for x in os.listdir(os.path.join(self.d, "b")) if x.endswith("_two")][0]
        with open(os.path.join(self.d, "b", d, "a.gsc"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "new")


if __name__ == "__main__":
    unittest.main()
