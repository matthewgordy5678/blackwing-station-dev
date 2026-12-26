"""the minimap pictures go into (a copy of) the game all or none, and can be undone. Run: py -3.12 -B test_minimap_put_in.py"""
import os, shutil, tempfile, unittest
from unittest import mock

ROOT = tempfile.mkdtemp()
os.environ.update(BW_PIG_KRONOS=ROOT + "/kronos", BW_PIG_STORE=ROOT + "/store", BW_PIG_WORKBENCH=ROOT + "/bench", BW_PIG_BUSY="")
import bw_put_in_game as P  # noqa: E402
import own_map_mini_topdown as T  # noqa: E402

T.LIVE_IMG = os.path.join(ROOT, "kronos", "mods", "blackwing_own_maps", "images")


def put(path, b):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b)


def read(n):
    with open(os.path.join(T.LIVE_IMG, n), "rb") as f:
        return f.read()


class PutIn(unittest.TestCase):
    def setUp(s):
        shutil.rmtree(ROOT, ignore_errors=True)
        s.built = []
        for n in ("a.png", "b.png"):
            put(os.path.join(T.LIVE_IMG, n), b"old " + n.encode())
            put(os.path.join(ROOT, "staged", n), b"new " + n.encode())
            s.built.append((n, os.path.join(ROOT, "staged", n)))
        os.environ["BW_PIG_BUSY"] = ""

    def test_in_and_undo(s):
        s.assertTrue(T.put_in(s.built, log=lambda *a: None))
        s.assertEqual((read("a.png"), read("b.png")), (b"new a.png", b"new b.png"))
        P.undo(P.writes()[0]["id"], log=lambda *a: None)
        s.assertEqual((read("a.png"), read("b.png")), (b"old a.png", b"old b.png"))

    def test_second_copy_fails(s):
        real = shutil.copyfile

        def fail(src, dst, **kw):
            if src.endswith("b.png") and "staged" in src:
                raise OSError("disk full")
            return real(src, dst, **kw)
        with mock.patch.object(T.shutil, "copyfile", fail), s.assertRaises(OSError):
            T.put_in(s.built, log=lambda *a: None)
        s.assertEqual((read("a.png"), read("b.png")), (b"old a.png", b"old b.png"))

    def test_game_open(s):
        os.environ["BW_PIG_BUSY"] = "cod25"
        s.assertFalse(T.put_in(s.built, log=lambda *a: None))
        s.assertEqual(read("a.png"), b"old a.png")


if __name__ == "__main__":
    unittest.main()
