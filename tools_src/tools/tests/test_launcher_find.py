import unittest
import importlib.machinery
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(ROOT / path))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(mod)
    return mod


L = load("launcher_find_test", "blackwing_launcher.pyw")
W = load("take_find_test", "tools/bw_take_all.pyw")


class Find(unittest.TestCase):
    def test_query(self):
        self.assertTrue(L.matches_query("BO3 ray-gun", "bo3", "zm_ray_gun"))
        self.assertFalse(L.matches_query("BO3 rail", "bo3", "zm_ray_gun"))

    def test_filter_keeps_key_and_warns(self):
        cards = [dict(name=n, key=k, sub="", pill=(s, "dim")) for n,k,s in
                 [("Alpha","o:a","IN BO7"),("Beta","o:b","NOT IN BO7")]]
        sections = [dict(title="Game modes", cards=cards, note="2 modes")]
        found = L.filter_maps(sections, "beta", "NOT IN BO7")
        self.assertIs(found[0]["cards"][0], cards[1])
        self.assertIn("all modes", found[0]["note"])
        self.assertEqual(len(sections[0]["cards"]), 2)
        self.assertFalse(L.filter_maps(sections, "beta", "IN BO7"))

    def test_button(self):
        a = L.Launcher.__new__(L.Launcher)
        calls = []
        a.open_tool = lambda *args: calls.append(args)
        a.take_everything("--all-games")
        self.assertEqual(calls[0][2:], ("--start", "--all-games"))


class Queue(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.rows = [dict(id=k, name=k, reader="own", state="part", what=["maps","hud","pictures"]) for k in ("a","A","../bad","b")]
        self.rows.append(dict(self.rows[0],id="unknown",reader="no"))
        self.run_one = lambda: "finished"

    def make(self):
        outer = self
        class Worker:
            full, stopping = "", False
            def __init__(self, row, tell):
                outer.calls.append(row["id"])
            def take(self, selected, resume):
                return outer.run_one()
            def stop(self):
                self.stopping = True
        return W.CopyQueue(self.rows, print, Worker, W.kinds)

    def test_order_and_skip(self):
        q = self.make()
        self.assertEqual(W.kinds(q.rows[0]), ["maps","pictures"])
        q.take()
        self.assertEqual(self.calls, ["a","b"])
        self.assertEqual(len(q.results), 5)

    def test_stop(self):
        q = self.make()
        self.run_one = lambda: q.stop() or "Stopped"
        self.assertEqual(q.take(), "Stopped")
        self.assertEqual(self.calls, ["a"])

    def test_storage(self):
        q = self.make()
        self.run_one = lambda: setattr(q.active, "full", "low") or "low"
        self.assertEqual(q.take(), "low")
        self.assertEqual(self.calls, ["a"])

    def test_error_isolated(self):
        q = self.make()
        self.run_one = lambda: 1/0
        q.take()
        self.assertEqual(self.calls, ["a","b"])
        self.assertIn("Error", q.results[-1][1])

    def test_lock(self):
        q = self.make()
        def nested():
            with self.assertRaises(RuntimeError):
                W.run_exclusive(self.make())
            return "done"
        self.run_one = nested
        W.run_exclusive(q)
        self.assertEqual(self.calls, ["a","b"])
        self.assertEqual(q.results[-1][1], "done")
