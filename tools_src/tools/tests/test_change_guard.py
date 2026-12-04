"""test_change_guard.py - sandbox tests for tools/change_guard.py (never touches the real files or snapshots)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import change_guard as CG  # noqa: E402


class T(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.d = self._t.name
        self.addCleanup(self._t.cleanup)
        roots = {n: os.path.join(self.d, n) for n in ("tools", "mods")}
        self.g = CG.Guard(os.path.join(self.d, "store"), roots, os.path.join(self.d, "guards.json"))
        self.w("tools/a.py", "one\ntwo\n")
        self.w("tools/b.json", "{}\n")
        self.w("mods/blackwing_menu/lua/m.lua", "x\n")
        self.w("mods/forge_tool/scripts/z.gsc", "not ours\n")
        self.w("mods/blackwing_menu/images/i.png", "pic")

    def w(self, key, text):
        p = os.path.join(self.d, *key.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)

    def kinds(self, res):
        return {r["file"]: r["kind"] for r in res["lost"]}

    def test_watches_only_our_code(self):
        self.assertEqual(sorted(self.g.scan()), ["mods/blackwing_menu/lua/m.lua", "tools/a.py", "tools/b.json"])

    def test_clean_new_changed_deleted(self):
        self.g.snapshot("s")
        r = self.g.check()
        self.assertFalse(r["lost"] or r["look"] or r["changed"] or r["new"])
        self.w("tools/a.py", "one\ntwo\nthree\n")
        self.w("tools/c.py", "c\n")
        os.remove(os.path.join(self.d, "tools", "b.json"))
        r = self.g.check()
        self.assertEqual([x["file"] for x in r["changed"]], ["tools/a.py"])
        self.assertEqual([x["file"] for x in r["new"]], ["tools/c.py"])
        self.assertEqual(self.kinds(r), {"tools/b.json": "deleted"})

    def test_old_version_copied_back_is_lost(self):
        self.g.snapshot("original")
        self.w("tools/a.py", "one\nFIXED\n")
        self.g.snapshot("fixed")
        self.w("tools/a.py", "one\ntwo\n")
        r = self.g.check()
        self.assertEqual(self.kinds(r), {"tools/a.py": "reverted"})
        self.assertIn("original", r["lost"][0]["why"])

    def test_line_endings_are_not_a_change(self):
        self.g.snapshot()
        self.w("tools/a.py", "one\r\ntwo\r\n")
        r = self.g.check()
        self.assertFalse(r["changed"] or r["lost"])

    def test_big_loss_is_look_at(self):
        self.w("tools/a.py", "\n".join("line %d" % i for i in range(60)))
        self.g.snapshot()
        self.w("tools/a.py", "\n".join("line %d" % i for i in range(10)))
        self.assertEqual([x["file"] for x in self.g.check()["look"]], ["tools/a.py"])

    def test_guard(self):
        with self.assertRaises(ValueError):
            self.g.add_guard("tools/a.py", "not there")
        self.g.add_guard("tools/a.py", "two", "the fix")
        self.assertFalse(self.g.check()["lost"])           # works without any snapshot
        self.w("tools/a.py", "one\n")
        self.assertEqual(self.kinds(self.g.check()), {"tools/a.py": "guard"})
        self.g.remove_guard(0)
        self.assertFalse(self.g.check()["lost"])

    def test_restore(self):
        s = self.g.snapshot()
        self.w("tools/a.py", "broken\n")
        kw = dict(backup_root=os.path.join(self.d, "bk"), lock_dir=os.path.join(self.d, "locks"))
        self.assertFalse(self.g.restore("tools/a.py", **kw)["done"])
        self.assertEqual(open(os.path.join(self.d, "tools", "a.py")).read(), "broken\n")
        r = self.g.restore("tools/a.py", s["id"], True, **kw)
        self.assertTrue(r["done"] and r["backup"])
        self.assertEqual(open(os.path.join(self.d, "tools", "a.py")).read(), "one\ntwo\n")
        saved = [f for dp, _d, fs in os.walk(kw["backup_root"]) for f in fs]
        self.assertIn("a.py", saved)
        with self.assertRaises(ValueError):
            self.g.restore("tools/../../x.py", **kw)

    def test_restore_respects_edit_lock(self):
        import edit_lock
        self.g.snapshot()
        locks = os.path.join(self.d, "locks")
        edit_lock.acquire(os.path.join(self.d, "tools", "a.py"), "someone", lock_dir=locks)
        with self.assertRaisesRegex(ValueError, "someone"):
            self.g.restore("tools/a.py", do_it=True, lock_dir=locks, backup_root=os.path.join(self.d, "bk"))

    def test_auto_snapshot_never_hides_a_loss(self):
        self.assertTrue(CG.auto_snapshot(guard=self.g)["snapshot"])
        self.assertIsNone(CG.auto_snapshot(guard=self.g)["snapshot"])      # still fresh
        os.remove(os.path.join(self.d, "tools", "a.py"))
        r = CG.auto_snapshot(hours=-1, guard=self.g)
        self.assertEqual(len(r["lost"]), 1)
        self.assertIsNone(r["snapshot"])

    def test_prune_keeps_needed_copies(self):
        keep, CG.KEEP = CG.KEEP, 2
        try:
            self.w("tools/a.py", "v1")
            self.g.snapshot()
            for v in ("v2", "v3"):
                self.w("tools/a.py", v)
                self.g.snapshot()
        finally:
            CG.KEEP = keep
        snaps = self.g.snapshots()
        self.assertEqual(len(snaps), 2)
        for s in snaps:
            for h in s["files"].values():
                self.g.read_blob(h)


if __name__ == "__main__":
    unittest.main()
