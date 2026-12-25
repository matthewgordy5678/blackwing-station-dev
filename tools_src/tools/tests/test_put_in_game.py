"""bw_put_in_game on a small copy of a game folder.   py -3.12 -B tools/test_put_in_game.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(os.environ.get("BW_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import bw_put_in_game as P

M = "mods/blackwing_menu/"


class Put(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="pig_", dir=os.environ.get("BW_TEST_TMP"))
        self.k = os.path.join(self.d, "kronos")
        os.environ.update(BW_PIG_KRONOS=self.k, BW_PIG_STORE=os.path.join(self.d, "store"), BW_PIG_WORKBENCH=self.d, BW_PIG_BUSY="", BW_PIG_WAIT="0", BW_PIG_ANSWER="no")
        self.put("../data/gsc_bundles/state.json", "notes")
        self.put("mods.json", "{}")
        self.put(M + "gsc_src/a.gsc", "old source\n")
        self.put(M + "gsc_src/b.gsc", "second\n")
        self.put(M + "scripts/zm_bwb_a.gsc", "old bundle\n")
        self.put(M + "lua/x.lua", "".join("line %d\n" % i for i in range(300)))
        self.said, self.packs = [], []
        P._test_pack[0] = self.pack
        self.first = self.all()

    def pack(self, log):
        self.packs.append(1)
        P._now[0] and self.put(M + "scripts/zm_bwb_a.gsc", "bundle of: " + self.get(M + "gsc_src/a.gsc"))
        self.put("../data/gsc_bundles/state.json", "new notes")
        return True, ""

    def p(self, rel):
        return os.path.join(self.k, *rel.split("/"))

    def put(self, rel, text):
        os.makedirs(os.path.dirname(self.p(rel)), exist_ok=True)
        with open(self.p(rel), "w", newline="") as fh:
            fh.write(text)

    def get(self, rel):
        with open(self.p(rel), newline="") as fh:
            return fh.read()

    def all(self):
        out = {}
        for a, _d, fs in os.walk(self.k):
            for f in fs:
                with open(os.path.join(a, f), "rb") as fh:
                    out[os.path.relpath(os.path.join(a, f), self.k).replace(os.sep, "/")] = fh.read()
        return out

    def do(self, fn, **kw):
        return P.guard("Test Maker", **dict({"shape": "tuple"}, **kw))(fn)(log=self.said.append)

    def test_source_is_packed_and_undone(self):
        def fn(log):
            self.put(M + "gsc_src/a.gsc", "new\n")
            self.put(M + "images/n.png", "picture")
            return True, "written"
        self.assertEqual(self.do(fn), (True, "written"))
        self.assertEqual((self.packs, self.get(M + "scripts/zm_bwb_a.gsc")), ([1], "bundle of: new\n"))
        w = P.writes()
        self.assertEqual((len(w), len(w[0]["files"]), w[0]["tool"]), (1, 4, "Test Maker"))
        P.undo(w[0]["id"], self.said.append)
        self.assertEqual(self.get("../data/gsc_bundles/state.json"), "notes")
        self.assertEqual(self.all(), self.first)
        self.assertTrue(os.path.isfile(os.path.join(P.store(), w[0]["id"], "new", M, "images", "n.png")))        # not deleted
        with self.assertRaises(P.Stop):
            P.undo(w[0]["id"])

    def test_every_way_to_write(self):
        out = os.path.join(self.d, "staged.txt")
        with open(out, "w") as fh:
            fh.write("staged")

        def fn(log):
            shutil.copy2(out, self.p("mods.json"))
            shutil.copyfile(out, self.p(M + "lua/new1.lua"))
            shutil.copy(out, self.p("mods/n2.lua"))
            with open(self.p(M + "lua/x.lua") + ".tmp", "w") as fh:
                fh.write("".join("line %d\n" % i for i in range(301)))
            os.replace(self.p(M + "lua/x.lua") + ".tmp", self.p(M + "lua/x.lua"))
            shutil.move(self.p(M + "scripts/zm_bwb_a.gsc"), self.p(M + "scripts/other.gsc"))
            os.remove(self.p(M + "gsc_src/b.gsc"))
            with open(self.p("blackwing_x.json"), "ab") as fh:
                fh.write(b"1")
            h = os.open(self.p("low.txt"), os.O_CREAT | os.O_WRONLY)
            os.write(h, b"x")
            os.close(h)
            return True, ""
        self.assertTrue(self.do(fn)[0])
        self.assertNotEqual(self.all(), self.first)
        P.undo(P.writes()[0]["id"], self.said.append)
        self.assertEqual(self.all(), self.first)

    def test_a_failure_puts_everything_back(self):
        def crash(log):
            self.put(M + "gsc_src/a.gsc", "half")
            raise ValueError("x")

        def no(log):
            self.put(M + "gsc_src/a.gsc", "half")
            return False, "it did not compile"
        with self.assertRaises(ValueError):
            self.do(crash)
        self.assertEqual(self.all(), self.first)
        self.assertEqual(self.do(no), (False, "it did not compile"))
        self.assertEqual((self.all(), P.writes(), self.packs), (self.first, [], []))

    def test_packing_fails(self):
        def crash(log):
            raise OSError("no python")
        P._test_pack[0] = crash
        self.assertIn("no python", self.do(lambda log: (self.put(M + "gsc_src/a.gsc", "new"), (True, ""))[1])[1])
        self.assertEqual(self.all(), self.first)
        P._test_pack[0] = lambda log: (False, "red")
        r = self.do(lambda log: (self.put(M + "gsc_src/a.gsc", "new"), (True, ""))[1])
        self.assertFalse(r[0])
        self.assertIn("red", r[1])
        self.assertEqual(self.all(), self.first)

    def test_bo7_is_open(self):
        os.environ["BW_PIG_BUSY"] = "cod25"
        ran = []
        for shape, want in (("tuple", (False, P.CLOSED)), ("bool", False)):
            self.assertEqual(self.do(lambda log: ran.append(1), shape=shape), want)
        self.assertFalse(self.do(lambda log: ran.append(1), shape="dict")["ok"])
        with self.assertRaises(P.Stop):
            self.do(lambda log: ran.append(1), shape=None)
        self.assertEqual((ran, self.all()), ([], self.first))

    def test_a_check_only_call_is_left_alone(self):
        os.environ["BW_PIG_BUSY"] = "cod25"
        f = P.guard("T", "dict", when=lambda apply=False, **k: apply)(lambda apply=False: {"ok": True, "a": apply})
        self.assertEqual((f()["ok"], f(apply=True)["ok"]), (True, False))

    def test_much_would_go(self):
        def fn(log):
            self.put(M + "lua/x.lua", "line 1\n")
            return True, ""
        self.assertFalse(self.do(fn)[0])
        self.assertEqual(self.all(), self.first)
        os.environ["BW_PIG_ANSWER"] = "yes"
        self.assertTrue(self.do(fn)[0])
        self.assertEqual(self.get(M + "lua/x.lua"), "line 1\n")

    def test_answer_only_on_a_copy(self):
        os.environ["BW_PIG_ANSWER"] = "yes"
        k = os.environ.pop("BW_PIG_KRONOS")
        try:
            self.assertFalse(P.ask("?"))
        finally:
            os.environ["BW_PIG_KRONOS"] = k

    def test_undo_brings_the_time_back(self):
        f = os.path.join(self.k, M + "scripts/t.gsc")
        c = os.path.join(self.k, M + "scripts/compiled/t.gscc")
        for late in (False, True):                      # late = Kronos compiled the new script before the undo
            self.put(M + "scripts/t.gsc", "old\n")
            self.put(M + "scripts/compiled/t.gscc", "c")
            os.utime(f, (1e9, 1e9))
            os.utime(c, (1e9 + 5, 1e9 + 5))
            self.assertTrue(self.do(lambda log: (self.put(M + "scripts/t.gsc", "new\n"), (True, ""))[1])[0])
            if late:
                os.utime(c)
            P.undo(P.writes()[0]["id"])
            self.assertEqual(self.get(M + "scripts/t.gsc"), "old\n")
            self.assertEqual(os.path.getmtime(f) == 1e9, not late)

    def test_notes_of_a_later_packing_stay(self):
        m = P._merge({"bundles": {"a": 1}, "n": 1}, {"bundles": {"a": 2}, "n": 2}, {"bundles": {"a": 2, "b": 7}, "n": 3})
        self.assertEqual(m, {"bundles": {"a": 1, "b": 7}, "n": 3})

    def test_undo_keeps_newer_work(self):
        for t in ("one\n", "two\n"):
            self.do(lambda log, t=t: (self.put(M + "lua/y.lua", t), (True, ""))[1])
        two, one = P.writes()
        with self.assertRaises(P.Stop) as e:
            P.undo(one["id"])
        self.assertIn("first", str(e.exception))
        self.put(M + "lua/y.lua", "by hand\n")
        with self.assertRaises(P.Stop) as e:
            P.undo(two["id"])
        self.assertIn("newer work", str(e.exception))
        self.assertEqual(self.get(M + "lua/y.lua"), "by hand\n")
        self.put(M + "lua/y.lua", "two\n")
        P.undo(two["id"], self.said.append)
        P.undo(one["id"], self.said.append)
        self.assertEqual(self.all(), self.first)

    def test_notes_checked_before_any_restore_and_retry(self):
        state = Path(P.state_file())
        state.write_bytes(b'{"a":1}')
        with patch.object(P, '_test_pack', [lambda log: (state.write_bytes(b'{"a":2}') > 0, '')]):
            self.do(lambda log: (self.put(M + "gsc_src/a.gsc", "changed"), (True, ""))[1])
        record = P.writes()[0]
        after = Path(P.store(), record["id"], "state_after.json")
        valid, later = after.read_bytes(), b'{"a":2,"later":7}'
        original_sha = P.sha

        def deny_state(path):
            if Path(path) == state:
                raise PermissionError("access denied")
            return original_sha(path)

        with patch.object(P, 'sha', deny_state), self.assertRaisesRegex(P.Stop, 'access denied'):
            P.undo(record["id"], self.said.append)
        self.assertEqual(P.writes()[0], record)
        for file, bad in [(after, None), (after, b'{'), (after, b'{}'),
                          (state, None), (state, b'{'), (state, b'[]')]:
            with self.subTest(file=file, bad=bad):
                after.write_bytes(valid)
                state.write_bytes(later)
                if bad is None:
                    file.replace(file.with_suffix('.missing'))
                else:
                    file.write_bytes(bad)
                with patch.object(P, '_restore') as restore, self.assertRaisesRegex(P.Stop, 'packer'):
                    P.undo(record["id"], self.said.append)
                restore.assert_not_called()
                self.assertEqual(P.writes()[0], record)
                self.assertFalse(any(s.startswith("Undone:") for s in self.said))
        state.write_bytes(later)
        P.undo(record["id"], self.said.append)
        self.assertEqual(json.loads(state.read_bytes()), {"a": 1, "later": 7})
        self.assertEqual(self.all(), self.first)

    def test_damaged_backup(self):
        self.do(lambda log: (self.put("mods.json", "[]"), self.put(M + "lua/z.lua", "z"), (True, ""))[2])
        w, now = P.writes()[0], self.all()
        with open(os.path.join(P.store(), w["id"], "was", "mods.json"), "w") as fh:
            fh.write("broken")
        with self.assertRaises(P.Stop):
            P.undo(w["id"])
        self.assertEqual(self.all(), now)

    def test_second_name_of_a_file_stays(self):
        os.link(self.p("mods.json"), self.p("second.json"))
        self.do(lambda log: (self.put("mods.json", "[1]"), (True, ""))[1])
        P.undo(P.writes()[0]["id"], self.said.append)
        self.assertTrue(os.path.samefile(self.p("mods.json"), self.p("second.json")))
        self.assertEqual(self.get("second.json"), "{}")

    def test_outside_and_packs(self):
        self.put("mods/g/mod.ff", "pack")

        def fn(log):
            self.put("mods/g/mod.ff", "pack2")
            with open(os.path.join(self.d, "own_data.json"), "w") as fh:
                fh.write("1")
            return True, ""
        self.do(fn)
        w = P.writes()[0]
        self.assertEqual((w["files"], w["zones"]), ([], ["mods/g/mod.ff"]))

    def test_nothing_changed_leaves_no_line(self):
        self.do(lambda log: (True, "same"))
        self.assertEqual(P.writes(), [])

    def test_a_copy_of_the_game_is_left_alone(self):
        def fn(log):
            self.put("mods.json", "[]")
            return True, ""
        fn = type(fn)(fn.__code__, dict(fn.__globals__, KRONOS=self.d), closure=fn.__closure__)
        os.environ["BW_PIG_BUSY"] = "cod25"
        self.assertTrue(P.guard("T", "tuple")(fn)(log=print)[0])
        self.assertEqual(P.writes(), [])

    def test_one_at_a_time(self):
        with P.Turn():
            r = self.do(lambda log: (True, ""))
        self.assertFalse(r[0])
        self.assertIn("Another", r[1])

    def test_a_guarded_one_in_a_guarded_one(self):
        inner = P.guard("Inner", "tuple")(lambda log: (self.put(M + "lua/q.lua", "q"), (True, ""))[1])
        self.assertTrue(self.do(lambda log: inner(log))[0])
        self.assertEqual([d["tool"] for d in P.writes()], ["Test Maker"])

    def test_a_program_the_tool_starts(self):
        code = ("import sys; sys.path[:0] = %r; import bw_put_in_game as P\n"
                "def f(log=print):\n    open(sys.argv[1] + '/c.lua', 'w').write('c'); open(sys.argv[1] + '/x.lua', 'a').write('more'); return False, ''\n"
                "P.guard('Child', 'tuple')(f)()" % [q for q in sys.path if q])

        def fn(log):
            self.put(M + "lua/first.lua", "1")
            subprocess.run([sys.executable, "-B", "-c", code, self.p(M + "lua")], check=True)
            self.put(M + "lua/c.lua", "parent")
            return True, ""
        self.assertTrue(self.do(fn)[0])
        self.assertTrue(self.get(M + "lua/x.lua").endswith("more"))
        w = P.writes()
        self.assertEqual((len(w), sorted(os.path.basename(f["path"]) for f in w[0]["files"])), (1, ["c.lua", "first.lua", "x.lua"]))
        self.assertNotIn("BW_PIG_INSIDE", os.environ)
        P.undo(w[0]["id"], self.said.append)
        self.assertEqual(self.all(), self.first)

    def test_command_line_needs_a_person(self):
        self.do(lambda log: (self.put("mods.json", "[]"), (True, ""))[1])
        r = subprocess.run([sys.executable, "-B", P.__file__, "undo", P.writes()[0]["id"]], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           env=dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path)))
        self.assertEqual((r.returncode, self.get("mods.json")), (1, "[]"), r.stderr)

    def test_window(self):
        import tkinter as tk
        from tkinter import messagebox
        self.do(lambda log: (self.put("mods.json", "[]"), (True, ""))[1])
        root = tk.Tk()
        root.withdraw()
        old = messagebox.askyesno, messagebox.showinfo
        seen = []
        messagebox.askyesno, messagebox.showinfo = lambda *a, **k: seen.append(a[1]) or True, lambda *a, **k: seen.append(a[1])
        try:
            self.assertEqual(P.menu(root).entrycget(0, "label"), "In the game")
            w = P.window(root)
            w.tree.selection_set(w.tree.get_children()[0])
            w.go()
            end = time.time() + 30
            while root._pig_busy and time.time() < end:  # the undo runs beside the window
                root.update()
                time.sleep(0.02)
            self.assertEqual(self.all(), self.first)
            self.assertIn("Undone", seen[-1])
            P.window(root, True)
            self.assertIn("Nothing to undo", seen[-1])
        finally:
            messagebox.askyesno, messagebox.showinfo = old
            root.destroy()


class Rev2(Put):
    """12-25: new files of the packer, and room"""

    def test_a_new_file_of_the_packer_goes_with_undo(self):
        old = P._test_pack[0]

        def pack(log):
            P._now[0], was = None, P._now[0]                    # the real packer is a program of its own: nobody sees it write
            self.put(M + "scripts/compiled/zm_bwb_new.gscc", "new")
            P._now[0] = was
            return old(log)
        P._test_pack[0] = pack
        self.do(lambda log: (self.put(M + "gsc_src/a.gsc", "new source\n"), (True, "ok"))[1])
        w = P.writes()[0]
        self.assertIn(M + "scripts/compiled/zm_bwb_new.gscc", [f["path"] for f in w["files"]])
        P.undo(w["id"], self.said.append)
        self.assertEqual(self.all(), self.first)

    def test_no_room_puts_all_back(self):
        room = iter([(set(), 0), ({"big.gsc of x"}, 5000)])
        was, P.no_place = P.no_place, lambda: next(room)
        try:
            r = self.do(lambda log: (self.put(M + "gsc_src/a.gsc", "new source\n"), (True, "ok"))[1])
        finally:
            P.no_place = was
        self.assertFalse(r[0])
        self.assertIn("no room", r[1])
        self.assertIn("5,000", r[1])
        self.assertEqual(self.all(), self.first)


if __name__ == "__main__":
    unittest.main()
