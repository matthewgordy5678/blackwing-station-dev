import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools import bw_test_scheduler as S

OK = {"bo7_running": False, "ram_free_mb": 20000, "cpu_pct": 10.0, "gpu": {"vram_free_mb": 8000},
      "disk_free_gb": {"C": 40.0, "E": 100.0}}


class SchedulerPolicy(unittest.TestCase):
    def snap(self, **k):
        d = dict(OK)
        d.update(k)
        return d

    def test_idle_allows_heavy(self):
        self.assertEqual(S.verdict(self.snap(), True), (True, "ok"))

    def test_bo7_defers_heavy_but_not_light(self):
        s = self.snap(bo7_running=True)
        self.assertFalse(S.verdict(s, True)[0])
        self.assertTrue(S.verdict(s, False)[0])

    def test_one_heavy_at_a_time(self):
        self.assertFalse(S.verdict(self.snap(), True, heavy_running=True)[0])

    def test_low_ram_cpu_vram_disk_defer(self):
        self.assertFalse(S.verdict(self.snap(ram_free_mb=4000), True)[0])
        self.assertFalse(S.verdict(self.snap(ram_free_mb=1000), False)[0])
        self.assertFalse(S.verdict(self.snap(cpu_pct=95.0), True)[0])
        self.assertFalse(S.verdict(self.snap(gpu={"vram_free_mb": 500}), True)[0])
        self.assertFalse(S.verdict(self.snap(disk_free_gb={"C": 5.0}), False)[0])

    def test_failure_classification(self):
        self.assertEqual(S.classify_failure("numpy ArrayMemoryError: Unable to allocate 384 MiB", False, False), "RESOURCE")
        self.assertEqual(S.classify_failure("", True, True), "RESOURCE")       # timeout while gaming
        self.assertEqual(S.classify_failure("", True, False), "DEFECT")        # timeout with free resources
        self.assertEqual(S.classify_failure("AssertionError: 75 != 74", False, True), "DEFECT")

    def test_both_styles_detected(self):
        with tempfile.TemporaryDirectory() as td:
            a, b = Path(td, "test_a.py"), Path(td, "test_b.py")
            a.write_text("import unittest\nclass T(unittest.TestCase):\n    pass\n")
            b.write_text("def check(n, c):\n    pass\nif __name__ == '__main__':\n    pass\n")
            self.assertEqual(S.style_of(a), "unittest")
            self.assertEqual(S.style_of(b), "script")
            self.assertEqual(S.command_for(b)[-1], str(b))

    def test_a_test_out_of_memory_gets_one_more_try(self):
        """run_one gives a new result every time: the second failure is written down, the run ends"""
        ran, p = [], Path("test_big.py")

        def one(path, timeout, snap):
            ran.append(path.name)
            if len(ran) > 5:
                raise AssertionError("it never ends")
            return {"status": "RESOURCE", "rc": 1, "sec": 0.0}
        with mock.patch.multiple(S, run_one=one, discover=lambda only: [p], known_seconds=dict, save_state=lambda st: None, snapshot=lambda fast=False: self.snap(), summarize=lambda st: {}):
            st = S.schedule()
            self.assertEqual((ran, st["results"][p.name]["status"], st["results"][p.name]["retried"]), ([p.name] * 2, "RESOURCE", 1))
            for old in ({"status": "RESOURCE"}, {"status": "RESOURCE", "retried": 1}):      # resumed: like every test without a PASS it runs once, never twice
                ran.clear()
                with mock.patch.object(S, "load_state", lambda: {"results": {p.name: old}}):
                    S.schedule(resume=True)
                self.assertEqual(ran, [p.name])

    def test_known_script_tests_are_script_style(self):
        self.assertEqual(S.style_of(S.HERE / "tests" / "test_map_budget.py"), "script")


if __name__ == "__main__":
    unittest.main()
