"""test_relic_windows.py - the Relic Maker's newer windows + the reward list. Opens windows, writes nothing."""
import copy
import os
import sys
import tkinter as tk
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import relic_maker_extra as X  # noqa: E402


class T(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        X.style(self.root)

    def tearDown(self):
        self.root.destroy()

    def test_rewards_file(self):
        errs, _n = X.RW.validate(X.RW.load())
        self.assertEqual(errs, [])

    def test_status(self):
        D = X.C.load()
        n = {}
        for r in D["relics"]:
            k = X.status(r)[0]
            n[k] = n.get(k, 0) + 1
        self.assertEqual(sum(1 for r in D["relics"] if r.get("source") == "hunt" and X.status(r)[0] == "Yes"), 66)
        self.assertGreater(n["Needs map"] + n["Not yet"], 100)

    def test_trials_change_and_refuse(self):
        t = X.TrialEditor(self.root)
        first = X.RH.rows(t.H)[1][1]["id"]               # 12-03: the second one, its effect has a number
        t.tree.selection_set(first)
        self.root.update()
        t.v["name"].set("Test Plate")
        self.assertTrue(t.apply())
        self.assertEqual(X.RH.rows(t.H)[1][1]["name"], "Test Plate")
        before = copy.deepcopy(t.H)
        for k, bad in (("name", ""), ("name", 'a"b'), ("need", "x"), ("need", "999"), ("value", "5")):
            old = t.v[k].get()
            t.v[k].set(bad)
            self.assertFalse(t.apply(), (k, bad))
            t.v[k].set(old)
        self.assertEqual(t.H, before)

    def test_every_trial_row_round_trips(self):
        t = X.TrialEditor(self.root)
        before = copy.deepcopy(t.H)
        for _m, r in X.RH.rows(before):
            t.tree.selection_set(r["id"])
            self.root.update()
            self.assertTrue(t.apply(), r["id"])
        self.assertEqual(t.H, before)

    def test_rewards_add_move_remove(self):
        w = X.RewardEditor(self.root)
        n = len(w.rows())
        w.add()
        self.assertEqual(len(w.rows()), n + 1)
        self.assertEqual(X.RW.validate(w.R)[0], [])
        with mock.patch.object(X.messagebox, "askyesno", return_value=True):
            w.remove()
        self.assertEqual(len(w.rows()), n)

    def test_page(self):
        if not X.can_draw():
            self.skipTest("no lupa / Pillow")
        p = X.PageView(self.root)
        self.assertIsNotNone(p.L, p.note.cget("text"))
        for m in ("No relics found", "Every relic found"):
            p.mode.set(m)
            p.restart()
            self.assertIsNotNone(p.L, p.note.cget("text"))


if __name__ == "__main__":
    unittest.main()
