"""Tests for tools\\project_history.py and tools\\edit_lock.py (12-01).

    py -3.12 -I tools\\tests\\test_project_history.py

Temp folders only: real data\\maps, data\\maps_history and data\\locks are never touched.
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import edit_lock as L  # noqa: E402
import project_history as H  # noqa: E402

REAL = [os.path.normcase(os.path.abspath(p)) for p in (H.MAPS_DIR, H.HISTORY_DIR, L.LOCK_DIR)]


def proj(n_rooms=2, n_walls=3, n_doors=1, title="t"):
    return {"format": "bw_map", "map": "demo", "title": title,
            "rooms": [{"id": "r%d" % i, "pos": [i * 100, 0, 0]} for i in range(n_rooms)],
            "walls": [{"id": "w%d" % i, "center": [i * 10, 5, 0], "room": "r0"} for i in range(n_walls)],
            "doors": [{"id": "d%d" % i, "pos": [0, i * 10, 0]} for i in range(n_doors)]}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bw_hist_test_")
        self.maps = os.path.join(self.tmp, "data", "maps")
        self.hist = os.path.join(self.tmp, "data", "maps_history")
        self.locks = os.path.join(self.tmp, "data", "locks")
        os.makedirs(self.maps)
        for p in (self.maps, self.hist, self.locks):
            self.assertNotIn(os.path.normcase(os.path.abspath(p)), REAL)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def raw(p):
        with open(p, "rb") as f:
            return f.read()

    def jload(self, p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def write(self, name, data):
        p = os.path.join(self.maps, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return p


class HistoryTests(Base):
    def test_history_outside_maps(self):
        self.assertNotEqual(os.path.dirname(H.HISTORY_DIR), H.MAPS_DIR)
        self.assertFalse(os.path.normcase(H.HISTORY_DIR).startswith(os.path.normcase(H.MAPS_DIR) + os.sep))

    def test_snapshot_list_dedupe(self):
        p = self.write("demo.json", proj())
        r1 = H.snapshot(p, "first", "Kilo", history_dir=self.hist)
        self.assertEqual(r1["counts"], {"rooms": 2, "walls": 3, "doors": 1})
        self.assertEqual(r1["author"], "Kilo")
        self.assertTrue(r1["id"].endswith("_Kilo"))
        self.assertTrue(os.path.exists(os.path.join(self.hist, "demo", r1["file"])))
        self.assertIsNone(H.snapshot(p, "same", "Kilo", history_dir=self.hist))
        self.write("demo.json", proj(n_rooms=3))
        r2 = H.snapshot(p, "second", "Codex/AI x", history_dir=self.hist)
        self.assertEqual(r2["author"], "Codex-AI-x")
        rows = H.list_versions(p, self.hist)
        self.assertEqual([r["id"] for r in rows], [r2["id"], r1["id"]])
        self.assertEqual(H.load_version(p, "latest", self.hist), self.raw(p))
        self.assertEqual(len(json.loads(H.load_version(p, r1["id"], self.hist))["rooms"]), 2)
        # key form + maps_dir
        self.assertEqual(len(H.list_versions(H.project_path("demo", self.maps), self.hist)), 2)

    def test_plan_has_own_history(self):
        self.write("demo.json", proj())
        pp = self.write("demo_plan.json", {"tool": "x", "rooms": []})
        H.snapshot("demo", maps_dir=self.maps, history_dir=self.hist)
        H.snapshot(pp, history_dir=self.hist)
        self.assertTrue(os.path.isdir(os.path.join(self.hist, "demo_plan")))
        self.assertEqual(len(H.list_versions("demo_plan", self.hist)), 1)

    def test_is_project_file(self):
        self.assertTrue(H.is_project_file(self.write("a.json", proj())))
        self.assertTrue(H.is_project_file(self.write("a_plan.json", {"x": 1})))
        self.assertFalse(H.is_project_file(self.write("_room_clipboard.json", proj())))
        self.assertFalse(H.is_project_file(self.write("a_play.json", proj())))
        self.assertFalse(H.is_project_file(self.write("host_arenas.json", {"zm_x": [1, 2]})))
        self.assertFalse(H.is_project_file(self.write("list.json", [1, 2])))
        self.assertEqual(sorted(os.path.basename(p) for p in H.list_projects(self.maps)), ["a.json", "a_plan.json"])

    def test_restore_dry_and_real(self):
        p = self.write("demo.json", proj())
        v1 = H.snapshot(p, history_dir=self.hist)
        self.write("demo.json", proj(n_rooms=5, title="new"))
        before = self.raw(p)
        rep = H.restore(p, v1["id"], dry_run=True, history_dir=self.hist)
        self.assertTrue(rep["dry_run"])
        self.assertEqual(self.raw(p), before)
        self.assertGreater(rep["diff"]["total_changes"], 0)
        rep = H.restore(p, v1["id"][:20], dry_run=False, author="Claude", history_dir=self.hist)
        self.assertTrue(rep["restored"])
        self.assertEqual(len(self.jload(p)["rooms"]), 2)
        bk = H.load_version(p, rep["backup_of_current"], self.hist)
        self.assertEqual(bk, before)
        self.assertEqual(H.diff_summary(p, rep["new_version"], history_dir=self.hist)["identical"], True)

    def test_diff_summary_counts_fallback(self):
        p = self.write("demo_plan.json", {"rooms": [1, 2]})
        H.snapshot(p, history_dir=self.hist)
        self.write("demo_plan.json", {"rooms": [1, 2, 3, 4]})
        d = H.diff_summary(p, "latest", history_dir=self.hist)
        self.assertFalse(d["identical"])
        self.assertEqual(d["counts"]["current"]["rooms"], 4)

    def test_ambiguous_and_missing(self):
        p = self.write("demo.json", proj())
        with self.assertRaises(KeyError):
            H.load_version(p, "latest", self.hist)
        H.snapshot(p, history_dir=self.hist)
        with self.assertRaises(KeyError):
            H.load_version(p, "nope", self.hist)

    def test_prune(self):
        p = self.write("demo.json", proj())
        folder = os.path.join(self.hist, "demo")
        for i in range(10):
            self.write("demo.json", proj(n_rooms=i + 1))
            H.snapshot(p, history_dir=self.hist)
        rows = H._read_index(folder)
        # spread the 10 versions over 10 fake days (oldest first)
        for i, r in enumerate(rows):
            r["stamp"] = "202611%02dT120000000000Z" % (i + 1)
        H._write_index(folder, rows)
        dry = H.prune("demo", keep_last=3, keep_daily=5, dry_run=True, history_dir=self.hist)
        self.assertEqual(len(dry["demo"]), 5)
        self.assertEqual(len(H._read_index(folder)), 10)
        res = H.prune(keep_last=3, keep_daily=5, history_dir=self.hist)
        self.assertEqual(len(res["demo"]), 5)
        left = H._read_index(folder)
        self.assertEqual(len(left), 5)
        gz = [n for n in os.listdir(folder) if n.endswith(".gz")]
        self.assertEqual(len(gz), 5)

    def test_watch_picks_up_foreign_edits(self):
        p = self.write("demo.json", proj())
        self.write("host_arenas.json", {"x": 1})
        state = {}
        made = H.watch_once(state, self.maps, None, self.hist, log=lambda *a: None)
        self.assertEqual([m["project"] for m in made], ["demo.json"])
        self.assertEqual(made[0]["author"], "unknown")
        # another AI edits the file while holding a lock -> attributed to it
        old_dir = L.LOCK_DIR
        L.LOCK_DIR = self.locks
        try:
            self.assertTrue(L.acquire(p, "AbacusAI", ttl=60))
            time.sleep(0.02)
            self.write("demo.json", proj(n_walls=9))
            self.assertEqual(H.watch_once(state, self.maps, None, self.hist, log=lambda *a: None), [])  # settling
            made = H.watch_once(state, self.maps, None, self.hist, log=lambda *a: None)
            self.assertEqual(len(made), 1)
            self.assertEqual(made[0]["author"], "AbacusAI")
            self.assertEqual(made[0]["counts"]["walls"], 9)
            L.release(p, "AbacusAI")
        finally:
            L.LOCK_DIR = old_dir
        self.assertEqual(H.watch_once(state, self.maps, None, self.hist, log=lambda *a: None), [])
        self.assertFalse(os.path.isdir(os.path.join(self.hist, "host_arenas")))

    def test_watch_loop(self):
        self.write("demo.json", proj())
        H.watch(self.maps, interval=0.01, history_dir=self.hist, max_loops=2, log=lambda *a: None)
        self.assertEqual(len(H.list_versions("demo", self.hist)), 1)

    def test_cli(self):
        self.write("demo.json", proj())
        self.assertEqual(H.main(["--maps-dir", self.maps, "--history-dir", self.hist, "snapshot", "demo"]), 0)
        self.assertEqual(H.main(["--maps-dir", self.maps, "--history-dir", self.hist, "list", "demo"]), 0)
        self.assertEqual(H.main(["--maps-dir", self.maps, "--history-dir", self.hist, "prune", "--dry-run"]), 0)


class LockTests(Base):
    def setUp(self):
        super().setUp()
        self.f = os.path.join(self.maps, "demo.json")

    def test_acquire_release_who(self):
        self.assertIsNone(L.who_has(self.f, self.locks))
        self.assertTrue(L.acquire(self.f, "Kilo", ttl=60, lock_dir=self.locks))
        info = L.who_has(self.f, self.locks)
        self.assertEqual(info["owner"], "Kilo")
        self.assertEqual(info["pid"], os.getpid())
        self.assertIn("host", info)
        self.assertFalse(info["stale"])
        self.assertFalse(L.acquire(self.f, "Codex", ttl=60, lock_dir=self.locks))
        self.assertTrue(L.acquire(self.f, "Kilo", ttl=60, lock_dir=self.locks))  # re-entrant refresh
        self.assertFalse(L.release(self.f, "Codex", lock_dir=self.locks))
        self.assertTrue(L.release(self.f, "Kilo", lock_dir=self.locks))
        self.assertIsNone(L.who_has(self.f, self.locks))
        self.assertTrue(L.acquire(self.f, "Codex", ttl=60, lock_dir=self.locks))
        self.assertTrue(L.release(self.f, "Claude", force=True, lock_dir=self.locks))

    def test_stale_takeover_and_clear(self):
        self.assertTrue(L.acquire(self.f, "Kilo", ttl=0, lock_dir=self.locks))
        self.assertTrue(L.who_has(self.f, self.locks)["stale"])
        self.assertTrue(L.acquire(self.f, "Codex", ttl=60, lock_dir=self.locks))
        self.assertEqual(L.who_has(self.f, self.locks)["owner"], "Codex")
        other = os.path.join(self.maps, "other.json")
        L.acquire(other, "AbacusAI", ttl=0, lock_dir=self.locks)
        removed = L.clear_stale(self.locks)
        self.assertEqual([r["owner"] for r in removed], ["AbacusAI"])
        self.assertEqual([s["owner"] for s in L.status(self.locks)], ["Codex"])

    def test_different_paths_same_name(self):
        a = os.path.join(self.tmp, "a", "x.json")
        b = os.path.join(self.tmp, "b", "x.json")
        self.assertNotEqual(L.lock_file_for(a, self.locks), L.lock_file_for(b, self.locks))
        self.assertTrue(L.acquire(a, "Kilo", lock_dir=self.locks))
        self.assertTrue(L.acquire(b, "Codex", lock_dir=self.locks))

    def test_context_manager_and_wait(self):
        with L.lock(self.f, "Claude", ttl=60, wait=0, lock_dir=self.locks) as info:
            self.assertEqual(info["owner"], "Claude")
            with self.assertRaises(L.LockBusy):
                with L.lock(self.f, "Kilo", wait=0, lock_dir=self.locks):
                    pass
        self.assertIsNone(L.who_has(self.f, self.locks))
        # waiter gets it once the holder releases
        L.acquire(self.f, "Claude", ttl=60, lock_dir=self.locks)
        threading.Timer(0.3, lambda: L.release(self.f, "Claude", lock_dir=self.locks)).start()
        t0 = time.time()
        self.assertTrue(L.acquire(self.f, "Kilo", wait=5, lock_dir=self.locks, poll=0.05))
        self.assertLess(time.time() - t0, 4)

    def test_race_only_one_wins(self):
        wins = []

        def go(name):
            if L.acquire(self.f, name, ttl=60, lock_dir=self.locks):
                wins.append(name)
        ts = [threading.Thread(target=go, args=("ai%d" % i,)) for i in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(wins), 1)

    def test_cli(self):
        ld = ["--lock-dir", self.locks]
        self.assertEqual(L.main(ld + ["acquire", self.f, "--owner", "Kilo", "--note", "moving walls"]), 0)
        self.assertEqual(L.main(ld + ["acquire", self.f, "--owner", "Codex"]), 1)
        self.assertEqual(L.main(ld + ["status"]), 0)
        self.assertEqual(L.main(ld + ["who", self.f]), 0)
        self.assertEqual(L.main(ld + ["release", self.f, "--owner", "Codex"]), 1)
        self.assertEqual(L.main(ld + ["release", self.f, "--owner", "Kilo"]), 0)
        self.assertEqual(L.main(ld + ["clear-stale"]), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
