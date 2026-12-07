# owner: Claude 4 (ACTS-LOCK-161, 161b stale + FIFO). Temp folders only; acts.exe / BO7 checks are replaced.
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import bw_acts_lock as L  # noqa: E402

DEAD = 999999


class Base(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.p = os.path.join(self.td.name, "acts.lock")
        for name, val in (("acts_running", lambda: False),):
            m = mock.patch.object(L, name, val)
            m.start()
            self.addCleanup(m.stop)

    def tearDown(self):
        self.td.cleanup()

    def age(self, secs, path=None):
        t = time.time() - secs
        os.utime(path or self.p, (t, t))


class Lock(Base):
    def test_exclusive_and_release(self):
        self.assertTrue(L.try_acquire("a", self.p))
        self.assertFalse(L.try_acquire("b", self.p))
        self.assertEqual(L.read_lock(self.p)["task"], "a")
        self.assertFalse(L.release(self.p, pid=1))  # not ours
        self.assertTrue(L.release(self.p))
        self.assertTrue(L.try_acquire("b", self.p))

    def test_race_one_winner(self):
        wins = []
        go = threading.Event()

        def w(i):
            go.wait()
            if L.try_acquire("t%d" % i, self.p, pid=100000 + i):
                wins.append(i)
        ts = [threading.Thread(target=w, args=(i,)) for i in range(8)]
        [t.start() for t in ts]
        go.set()
        [t.join() for t in ts]
        self.assertEqual(len(wins), 1)

    # 161b: holder gone + no acts.exe -> stale after a 60 s grace (was 30 min)
    def test_dead_holder_stale_after_60s(self):
        L.try_acquire("old", self.p, pid=DEAD)
        self.age(30)
        self.assertFalse(L.is_stale(self.p))
        self.age(61)
        self.assertTrue(L.is_stale(self.p))
        self.assertTrue(L.try_acquire("new", self.p))
        self.assertEqual(L.read_lock(self.p)["task"], "new")

    def test_dead_holder_but_acts_running_is_not_stale(self):
        L.try_acquire("old", self.p, pid=DEAD)
        self.age(31 * 60)
        with mock.patch.object(L, "acts_running", lambda: True):
            self.assertFalse(L.is_stale(self.p))

    def test_live_pid_never_stale(self):
        L.try_acquire("me", self.p)  # our own live pid
        self.age(3600)
        self.assertFalse(L.is_stale(self.p))
        self.assertFalse(L.try_acquire("x", self.p))

    def test_unreadable_lock_keeps_30_min_rule(self):
        open(self.p, "w").write("{half")
        self.age(120)
        self.assertFalse(L.is_stale(self.p))
        self.age(31 * 60)
        self.assertTrue(L.is_stale(self.p))

    def test_run_waits_for_blocker_then_runs(self):
        seq = iter(["BO7 (cod25) running", None])
        msgs = []
        with mock.patch.object(L, "blocker", lambda: next(seq)):
            rc = L.run([sys.executable, "-c", "import sys; sys.exit(3)"], "t", self.p, poll=0, log=msgs.append)
        self.assertEqual(rc, 3)
        self.assertIn("waiting: BO7 (cod25) running", msgs)
        self.assertFalse(os.path.exists(self.p))                      # released
        self.assertEqual([n for n in os.listdir(L.queue_dir(self.p)) if n.endswith(".json")], [])   # ticket gone

    def test_cli_status(self):
        with mock.patch.object(L, "LOCK", self.p):
            self.assertEqual(L.main(["status"]), 0)


class Queue(Base):
    def test_order_and_dead_ticket_moved_not_deleted(self):
        alive = {11: True, 22: False, 33: True}.get
        a = L.take_ticket("a", self.p, pid=11, now_ns=1)
        b = L.take_ticket("b", self.p, pid=22, now_ns=2)
        c = L.take_ticket("c", self.p, pid=33, now_ns=3)
        live = L.tickets(self.p, alive)
        self.assertEqual([i["task"] for _p, i in live], ["a", "c"])
        self.assertTrue(os.path.isfile(os.path.join(L.queue_dir(self.p), "dead", os.path.basename(b))))
        self.assertTrue(L.my_turn(a, self.p, alive)[0])
        self.assertFalse(L.my_turn(c, self.p, alive)[0])
        L.drop_ticket(a)
        self.assertTrue(L.my_turn(c, self.p, alive)[0])

    def test_status_does_not_move_tickets(self):
        b = L.take_ticket("b", self.p, pid=DEAD, now_ns=2)
        self.assertEqual(L.tickets(self.p, lambda pid: False, move=False), [])
        self.assertTrue(os.path.isfile(b))

    def test_fifo_with_real_processes(self):
        """A holds the lock; B, C, D queue up in that order; they must run B, C, D (not whoever polls first)."""
        out = os.path.join(self.td.name, "order.txt")
        work = os.path.join(self.td.name, "work.py")
        with open(work, "w", encoding="utf-8") as f:
            f.write("import sys, time\n"
                    "open(sys.argv[1], 'a').write(sys.argv[2])\n"
                    "time.sleep(float(sys.argv[3]))\n")
        child = os.path.join(self.td.name, "child.py")
        with open(child, "w", encoding="utf-8") as f:
            # argv: name hold lock tools work out
            f.write("import sys\n"
                    "sys.path.insert(0, sys.argv[4])\n"
                    "import bw_acts_lock as L\n"
                    "L.blocker = lambda: None\n"
                    "L.acts_running = lambda: False\n"
                    "sys.exit(L.run([sys.executable, sys.argv[5], sys.argv[6], sys.argv[1], sys.argv[2]], sys.argv[1], "
                    "sys.argv[3], poll=0.05, log=lambda s: None))\n")
        procs = []
        for name, hold in (("A", "1.5"), ("B", "0.2"), ("C", "0.2"), ("D", "0.2")):
            procs.append(subprocess.Popen([sys.executable, child, name, hold, self.p, str(TOOLS), work, out]))
            time.sleep(0.4)
        for pr in procs:
            self.assertEqual(pr.wait(timeout=60), 0)
        self.assertEqual(open(out).read(), "ABCD")
        self.assertFalse(os.path.exists(self.p))


if __name__ == "__main__":
    unittest.main()
