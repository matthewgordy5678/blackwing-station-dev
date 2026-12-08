"""ACTS-PRIO-196(b) tests on a scratch lock (never E:/Blackwing_Temp/acts.lock). Target: tools/tests/test_acts_prio_196.py;
it loads ../bw_acts_lock.py (staged: staged/acts_prio_196/bw_acts_lock.py, installed: tools/bw_acts_lock.py)."""
import importlib.util, json, os, sys, tempfile, time, unittest, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("lk", os.path.join(HERE, "..", "bw_acts_lock.py"))
lk = importlib.util.module_from_spec(spec); spec.loader.exec_module(lk)
ALIVE = lambda pid: True


class Prio(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="actsprio_", dir=os.environ.get("BW_TEST_DIR"))
        self.lock = os.path.join(self.d, "acts.lock")
        self.now = 1_800_000_000.0

    def tk(self, sec_ago, pid, task, prio=None):
        return lk.take_ticket(task, self.lock, pid=pid, now_ns=int((self.now - sec_ago) * 1e9), prio=prio)

    def order(self):
        return [i["task"] for _p, i in lk.ordered(lk.tickets(self.lock, ALIVE), self.lock, self.now)]

    def test_fifo_without_prio(self):
        self.tk(300, 1, "looks"); self.tk(200, 2, "b"); self.tk(100, 3, "c")
        self.assertEqual(self.order(), ["looks", "b", "c"])

    def test_install_goes_to_front_of_queue(self):
        self.tk(300, 1, "looks"); self.tk(200, 2, "b"); self.tk(10, 3, "head160", "install")
        self.assertEqual(self.order(), ["head160", "looks", "b"])

    def test_two_installs_fifo_among_themselves(self):
        self.tk(300, 1, "looks"); self.tk(50, 2, "i1", "install"); self.tk(10, 3, "i2", "install")
        self.assertEqual(self.order(), ["i1", "i2", "looks"])

    def test_never_preempts_holder(self):
        self.assertTrue(lk.try_acquire("looks build", self.lock, pid=111))
        t = self.tk(10, 222, "head160", "install")
        first, _live = lk.my_turn(t, self.lock, ALIVE, self.now)
        self.assertTrue(first)                                   # first in queue ...
        self.assertFalse(lk.try_acquire("head160", self.lock, pid=222))   # ... but the holder keeps the lock
        self.assertEqual(lk.read_lock(self.lock)["pid"], 111)

    def test_protected_after_20_min(self):
        self.tk(lk.PROTECT_SECS + 5, 1, "old"); self.tk(100, 2, "young"); self.tk(10, 3, "inst", "install")
        self.assertEqual(self.order(), ["old", "inst", "young"])

    def test_jump_cap(self):
        os.makedirs(lk.queue_dir(self.lock), exist_ok=True)
        for k in range(lk.JUMP_CAP):
            with open(lk.jumps_path(self.lock), "a") as f:
                f.write(json.dumps({"t": self.now - 60 * (k + 1)}) + "\n")
        self.tk(300, 1, "looks"); self.tk(10, 2, "inst", "install")
        self.assertEqual(self.order(), ["looks", "inst"])        # cap reached: plain FIFO
        with open(lk.jumps_path(self.lock), "w") as f:            # jumps older than the window do not count
            f.write(json.dumps({"t": self.now - lk.JUMP_WINDOW - 1}) + "\n")
        self.assertEqual(self.order(), ["inst", "looks"])

    # 196b, Claude 8's cases: a corrupt jump log must not crash and must close the lane (plain FIFO)
    def corrupt(self, data):
        self.tk(300, 1, "looks"); self.tk(10, 2, "inst", "install")
        with open(lk.jumps_path(self.lock), "wb") as f:
            f.write(data)
        n, bad = lk.jumps_state(self.lock, self.now)
        self.assertTrue(bad)
        self.assertGreaterEqual(n, lk.JUMP_CAP)
        self.assertEqual(self.order(), ["looks", "inst"])

    def test_corrupt_null_t(self):
        self.corrupt(b'{"t": null}\n')

    def test_corrupt_dict_t(self):
        self.corrupt(b'{"t": {}}\n')

    def test_corrupt_non_utf8(self):
        self.corrupt(b'{"t": 1800000000}\n\xff\xfe\x80garbage\n')

    def test_corrupt_text_garbage(self):
        self.corrupt(b'this is not json\n')

    def test_corrupt_status_warns_no_rewrite(self):
        self.tk(10, 2, "inst", "install")
        p = lk.jumps_path(self.lock)
        with open(p, "wb") as f:
            f.write(b'{"t": null}\n')
        r = subprocess.run([sys.executable, os.path.join(HERE, "..", "bw_acts_lock.py"), "status"], capture_output=True,
                           text=True, env=dict(os.environ, BW_ACTS_LOCK=self.lock))
        self.assertEqual(r.returncode, 0)
        self.assertTrue(json.loads(r.stdout)["jumps_log_corrupt"])
        self.assertIn("WARNING", r.stderr)
        with open(p, "rb") as f:
            self.assertEqual(f.read(), b'{"t": null}\n')      # never rewritten

    def test_jump_logged(self):
        self.tk(300, 1, "looks"); t = self.tk(10, 2, "head160", "install")
        live = lk.ordered(lk.tickets(self.lock, ALIVE), self.lock, self.now)
        out = []
        rec = lk.note_jump(t, {"pid": 2, "task": "head160", "prio": "install"}, live, self.lock, self.now, log=out.append)
        self.assertEqual([p["task"] for p in rec["passed"]], ["looks"])
        self.assertEqual(lk.recent_jumps(self.lock, self.now), 1)
        self.assertIn("priority jump", out[0])

    def test_no_jump_logged_when_nothing_passed(self):
        t = self.tk(10, 2, "head160", "install")
        live = lk.ordered(lk.tickets(self.lock, ALIVE), self.lock, self.now)
        self.assertIsNone(lk.note_jump(t, {"pid": 2, "task": "head160", "prio": "install"}, live, self.lock, self.now, log=lambda m: None))
        self.assertEqual(lk.recent_jumps(self.lock, self.now), 0)

    def test_unknown_prio_refused(self):
        with self.assertRaises(ValueError):
            self.tk(10, 2, "x", "urgent")

    def test_old_ticket_without_prio_field(self):
        q = lk.queue_dir(self.lock); os.makedirs(q, exist_ok=True)
        with open(os.path.join(q, "%020d_%08d.json" % (int((self.now - 100) * 1e9), 9)), "w") as f:
            json.dump({"pid": 9, "task": "oldcaller"}, f)
        self.tk(10, 2, "inst", "install")
        self.assertEqual(self.order(), ["inst", "oldcaller"])

    def test_run_end_to_end_scratch(self):
        # real run() with a scratch lock, this pid alive, and a dead normal waiter ahead (moved to dead/, not deleted)
        lk.take_ticket("ghost", self.lock, pid=999999, now_ns=time.time_ns() - 10**9)
        old = lk.blocker; lk.blocker = lambda: None
        try:
            logs = []
            rc = lk.run([sys.executable, "-c", "print('ok')"], "inst", self.lock, poll=0.1, log=logs.append, prio="install")
        finally:
            lk.blocker = old
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.exists(self.lock))
        self.assertEqual(len(os.listdir(os.path.join(lk.queue_dir(self.lock), "dead"))), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
