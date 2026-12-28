# owner: Claude 4 (ACTS-LOCK-TESTS-289, 2026-12-07)
"""ACTS-LOCK-TESTS-289: acts.exe calls from tools and tests go through bw_acts_lock.subprocess_run.
No real acts.exe is ever started here: subprocess.run inside bw_acts_lock is mocked, the lock is a temp file and the
BO7 / acts blocker is patched. Run from tools: py -3.12 -m unittest tests.test_acts_lock_289"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import bw_acts_lock as L  # noqa: E402

# the 13 call sites the 289 probe found (file -> number of `_acts_run(` calls)
SITES = {"gsc_compile_checker.py": 2, "bo3_gums_ee/common.py": 1, "box_maker_core.py": 1, "round_build.py": 1,
         "enemy_build.py": 1, "gum_core.py": 1, "map_mood.py": 2, "mode_build.py": 1, "perk_machine_core.py": 1,
         "powerup_maker.py": 1, "sound_maker_core.py": 2, "tests/test_bo3_map_to_bo7_coordinates.py": 1}


_REAL_RUN = subprocess.run

class Base(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="acts289_"))
        self.addCleanup(shutil.rmtree, self.t, True)
        self.lock = str(self.t / "acts.lock")
        p = mock.patch.object(L, "blocker", lambda: None)   # never look at the real BO7 / acts processes
        p.start()
        self.addCleanup(p.stop)
        e = mock.patch.dict(os.environ, {}, clear=False)
        e.start()
        self.addCleanup(e.stop)
        os.environ.pop(L.HELD_ENV, None)
        self.seen = []

    def fake_run(self, cmd, *a, **kw):
        if isinstance(cmd, list) and cmd[:1] == ["tasklist"]:   # the lock's own pid checks: real, not recorded
            return _REAL_RUN(cmd, *a, **kw)
        self.seen.append({"cmd": cmd, "lock_exists": os.path.exists(self.lock), "env": kw.get("env")})
        return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")


class IsActs(unittest.TestCase):
    def test_names(self):
        for c in (["acts.exe", "gscc"], [r"C:\BO7 Kronos\cod25\kronos\tools\acts.exe", "-t", "gscc"], ["ACTS.EXE"],
                  ["acts"], '"C:\\x y\\acts.exe" gscc', "acts.exe -h"):
            self.assertTrue(L.is_acts(c), c)
        for c in (["python", "acts.exe"], ["cmd", "/c", "acts.exe"], ["facts.exe"], ["acts_helper.py"], [], ""):
            self.assertFalse(L.is_acts(c), c)


class SubprocessRun(Base):
    def test_other_commands_pass_straight_through(self):
        with mock.patch.object(L.subprocess, "run", self.fake_run):
            r = L.subprocess_run(["git", "status"], lock_path=self.lock, capture_output=True)
        self.assertEqual(r.returncode, 0)
        self.assertFalse(self.seen[0]["lock_exists"])
        self.assertFalse(os.path.exists(L.queue_dir(self.lock)) and os.listdir(L.queue_dir(self.lock)))

    def test_acts_runs_under_the_lock_and_releases_it(self):
        with mock.patch.object(L.subprocess, "run", self.fake_run):
            r = L.subprocess_run(["acts.exe", "gscc", "x.gsc"], lock_path=self.lock, lock_log=lambda m: None,
                                 capture_output=True, text=True, timeout=5)
        self.assertEqual((r.returncode, r.stdout), (0, "ok"))
        self.assertTrue(self.seen[0]["lock_exists"], "acts must run while the lock file exists")
        self.assertEqual(self.seen[0]["env"][L.HELD_ENV], self.lock, "the acts child is told the lock is held")
        self.assertFalse(os.path.exists(self.lock), "lock released afterwards")
        q = L.queue_dir(self.lock)
        self.assertEqual([f for f in os.listdir(q) if f.endswith(".json")] if os.path.isdir(q) else [], [])

    def test_lock_released_when_acts_raises(self):
        def boom(*a, **k):
            raise subprocess.TimeoutExpired("acts.exe", 1)
        with mock.patch.object(L.subprocess, "run", boom):
            with self.assertRaises(subprocess.TimeoutExpired):
                L.subprocess_run(["acts.exe", "gscc"], lock_path=self.lock, lock_log=lambda m: None)
        self.assertFalse(os.path.exists(self.lock))

    def test_held_env_passes_through_without_deadlock(self):
        L.try_acquire("outer run", self.lock)                  # the parent holds the lock ...
        os.environ[L.HELD_ENV] = self.lock                     # ... and told us so
        with mock.patch.object(L.subprocess, "run", self.fake_run):
            L.subprocess_run(["acts.exe", "gscc"], lock_path=self.lock, lock_wait=0)
        self.assertEqual(len(self.seen), 1)
        self.assertTrue(os.path.exists(self.lock), "the outer holder keeps its lock")

    def test_held_env_for_another_lock_does_not_count(self):
        os.environ[L.HELD_ENV] = str(self.t / "other.lock")
        L.try_acquire("someone else", self.lock, pid=os.getppid())   # a live other holder
        with mock.patch.object(L.subprocess, "run", self.fake_run):
            with self.assertRaises(L.ActsLockBusy):
                L.subprocess_run(["acts.exe", "gscc"], lock_path=self.lock, lock_wait=0, lock_log=lambda m: None)
        self.assertEqual(self.seen, [], "acts must not run without the lock")

    def test_wait_cap_raises_acts_lock_busy(self):
        L.try_acquire("someone else", self.lock, pid=os.getppid())
        with mock.patch.object(L.subprocess, "run", self.fake_run):
            with self.assertRaises(subprocess.SubprocessError) as cm:      # callers that catch SubprocessError cope
                L.subprocess_run(["acts.exe", "gscc"], lock_path=self.lock, lock_wait=0, lock_log=lambda m: None)
        self.assertIsInstance(cm.exception, L.ActsLockBusy)
        self.assertEqual(self.seen, [])
        q = L.queue_dir(self.lock)
        self.assertEqual([f for f in os.listdir(q) if f.endswith(".json")] if os.path.isdir(q) else [], [],
                         "the waiter's ticket is dropped on giving up")

    def test_bo7_running_blocks(self):
        with mock.patch.object(L, "blocker", lambda: "BO7 (cod25) running"), \
                mock.patch.object(L.subprocess, "run", self.fake_run):
            with self.assertRaises(L.ActsLockBusy) as cm:
                L.subprocess_run(["acts.exe", "gscc"], lock_path=self.lock, lock_wait=0, lock_log=lambda m: None)
        self.assertIn("BO7", str(cm.exception))
        self.assertEqual(self.seen, [])
        self.assertFalse(os.path.exists(self.lock))

    def test_wait_env_default(self):
        os.environ["BW_ACTS_LOCK_WAIT"] = "0"
        L.try_acquire("someone else", self.lock, pid=os.getppid())
        with mock.patch.object(L.subprocess, "run", self.fake_run):
            with self.assertRaises(L.ActsLockBusy):
                L.subprocess_run(["acts.exe"], lock_path=self.lock, lock_log=lambda m: None)


class RunSetsHeldForChildren(Base):
    def test_run_passes_held_env(self):
        seen = self.lock + ".seen"         # a real child says what it was given (run() keeps its number in the lock)
        code = "import os, sys; open(sys.argv[1], 'w').write(os.environ[sys.argv[2]])"
        self.assertEqual(L.run([sys.executable, "-c", code, seen, L.HELD_ENV], "suite", path=self.lock, poll=0, log=lambda m: None), 0)
        with open(seen) as f:
            self.assertEqual(f.read(), self.lock)
        self.assertFalse(os.path.exists(self.lock))


class CallSitesRouted(unittest.TestCase):
    def test_each_probed_site_uses_the_lock(self):
        for rel, n in SITES.items():
            src = (TOOLS / rel).read_text(encoding="utf-8")
            self.assertIn("from bw_acts_lock import subprocess_run as _acts_run", src, rel)
            self.assertEqual(len(re.findall(r"\b_acts_run\(", src)), n, rel)
            # rev2: no acts call in a covered file may bypass the lock (Claude 9: gscd lines)
            for line in src.splitlines():
                if re.search(r"subprocess\.run\(\s*\[\s*(ACTS|acts)\b", line):
                    self.fail("%s still calls acts directly: %s" % (rel, line.strip()))

    def test_sites_import_cleanly(self):
        # importing a tool must give it the real locked runner, not the fallback
        for mod in ("gum_core", "mode_build", "round_build", "map_mood"):
            m = __import__(mod)
            self.assertIs(m._acts_run, L.subprocess_run, mod)


if __name__ == "__main__":
    unittest.main()
