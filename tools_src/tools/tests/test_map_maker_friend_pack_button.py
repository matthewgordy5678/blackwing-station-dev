# owner: Claude 4; do not overwrite, extend via a new module
"""FRIEND-PACK-109 button in Blackwing Map Maker (Claude 1 decision 2026-12-07: the friend-facing EXE that already ships
own_map_share.py). File > "Check friend pack (read-only)..." -> own_map_share.verify_friend_pack. Only reads: the test
checks the real Kino pack against this PC (MATCH), a fake game folder (DIFFERENT), and that nothing in kronos changes."""
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import own_map_share as OMS  # noqa: E402

SRC = (TOOLS / "map_maker.pyw").read_text(encoding="utf-8")


def load_mm():
    ld = importlib.machinery.SourceFileLoader("map_maker_fp109", str(TOOLS / "map_maker.pyw"))
    spec = importlib.util.spec_from_loader(ld.name, ld)
    m = importlib.util.module_from_spec(spec)
    ld.exec_module(m)
    return m


def tree(d):
    out = {}
    for root, _ds, fs in os.walk(d):
        for f in fs:
            p = os.path.join(root, f)
            st = os.stat(p)
            out[p] = (st.st_size, st.st_mtime_ns)
    return out


class Wiring(unittest.TestCase):
    def test_menu_and_handler(self):
        self.assertIn('label="Check friend pack (read-only)...", command=self.check_friend_pack', SRC)
        self.assertIn("def check_friend_pack(self):", SRC)
        body = SRC.split("def check_friend_pack(self):")[1].split("\n    def ")[0]
        for bad in ("subprocess", "copy2", "write_text", "launch", "mods.json\", \"w"):
            self.assertNotIn(bad, body)

    def test_exe_ships_own_map_share(self):
        reg = json.loads((TOOLS / "registry" / "map_maker.json").read_text(encoding="utf-8"))
        self.assertEqual(reg["exe_name"], "Blackwing Map Maker")
        self.assertIn("tools\\own_map_share.py", reg["helpers"])


class Check(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mm = load_mm()
        cls.game = cls.mm.friend_pack_game_dir()

    def test_real_kino_pack_matches_and_reads_only(self):
        if not self.game:
            self.skipTest("no cod25 with kronos on this PC")
        mods = os.path.join(self.game, "kronos", "mods")
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "zm_theater.friendpack.json")
            pack = OMS.make_friend_pack("zm_theater", OMS.Paths(game_dir=self.game))
            Path(p).write_bytes(OMS._dump(pack))
            before = tree(mods)
            r = self.mm.friend_pack_check(p, self.game)
            self.assertEqual(before, tree(mods))
            self.assertTrue(r["match"], r["lines"][:5])
            self.assertTrue(r["lines"][0].startswith("MATCH"))
            fake = os.path.join(td, "cod25")
            os.makedirs(os.path.join(fake, "kronos", "mods"))
            r2 = self.mm.friend_pack_check(p, fake)
            self.assertFalse(r2["match"])
            self.assertTrue(r2["lines"][0].startswith("DIFFERENT"))

    def test_not_a_pack_is_refused(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "x.friendpack.json")
            Path(p).write_text('{"format": "nope"}', encoding="utf-8")
            with self.assertRaises(Exception) as e:
                self.mm.friend_pack_check(p, td)
            self.assertIn("not a Blackwing friend pack", str(e.exception))


if __name__ == "__main__":
    unittest.main()
