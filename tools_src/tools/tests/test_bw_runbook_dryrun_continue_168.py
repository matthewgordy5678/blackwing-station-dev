# owner: Claude 4 (DRYRUN-CONT-168). Continue mode of tools/bw_runbook_dryrun.py. Temp folders only.
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bw_runbook_dryrun as D  # noqa: E402
from tests.test_bw_runbook_dryrun import STEP, A, B, C, h  # noqa: E402

TOOL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bw_runbook_dryrun.py")


class Cont(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="bwrd168_")
        self.kronos = os.path.join(self.t, "kronos")
        self.repo = os.path.join(self.t, "repo")
        os.makedirs(os.path.join(self.kronos, "mods", "m", "scripts"))
        self.inst = os.path.join(self.kronos, "mods", "m", "scripts", "x.gsc")
        open(self.inst, "wb").write(A)
        for name, data in (("s2", B), ("s3", C)):
            os.makedirs(os.path.join(self.repo, "staged", name))
            open(os.path.join(self.repo, "staged", name, "x.gsc"), "wb").write(data)
        st = lambda k, w, s, e: STEP.format(key=k, kronos=self.kronos, want=w, src=s, expect=e)
        self.rb = os.path.join(self.t, "rb.md")
        open(self.rb, "w", encoding="utf-8").write(
            "# rb\n\n" + st("2b", h(A), "s2", h(B)) + st("2c", h(B), "s3", h(C)) + "## 3. next\n")
        self.scratch = os.path.join(self.t, "scratch")

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def part1(self):
        out, _ = D.dryrun(self.rb, "2b", "2b", self.scratch, self.kronos, self.repo)
        p = os.path.join(self.t, "p1.json")
        json.dump(out, open(p, "w"))
        return out, p

    def test_default_unchanged_plus_state(self):
        out, _ = D.dryrun(self.rb, "2b", "2c", self.scratch, self.kronos, self.repo)
        self.assertIsNone(out["first_stop"])
        self.assertNotIn("continued_from", out)
        self.assertIn("seeded", out["state"])

    def test_split_equals_whole_and_uses_scratch_not_game(self):
        whole, _ = D.dryrun(self.rb, "2b", "2c", os.path.join(self.t, "w"), self.kronos, self.repo)
        _, p = self.part1()
        open(self.inst, "wb").write(b"game changed meanwhile\n")   # part 2 must NOT read this
        out, _ = D.dryrun(self.rb, "2c", "2c", None, self.kronos, self.repo, previous=p)
        self.assertIsNone(out["first_stop"], out["steps"])
        self.assertEqual(out["final_files_in_scratch"], whole["final_files_in_scratch"])
        self.assertEqual(out["continued_from"]["range"], ["2b", "2b"])
        self.assertEqual(open(self.inst, "rb").read(), b"game changed meanwhile\n")   # game file never written

    def test_missing_output_fails_closed(self):
        out, p = self.part1()
        os.remove(os.path.join(self.scratch, "kronos", list(out["final_files_in_scratch"])[0]))
        with self.assertRaisesRegex(D.ContinueError, "missing"):
            D.dryrun(self.rb, "2c", "2c", None, self.kronos, self.repo, previous=p)

    def test_hash_mismatch_fails_closed(self):
        out, p = self.part1()
        open(os.path.join(self.scratch, "kronos", list(out["final_files_in_scratch"])[0]), "wb").write(b"tampered")
        with self.assertRaisesRegex(D.ContinueError, "changed"):
            D.dryrun(self.rb, "2c", "2c", None, self.kronos, self.repo, previous=p)

    def test_scratch_gone_fails_closed(self):
        _, p = self.part1()
        shutil.rmtree(self.scratch)
        with self.assertRaises(D.ContinueError):
            D.dryrun(self.rb, "2c", "2c", None, self.kronos, self.repo, previous=p)

    def test_overlap_and_bad_json_refused(self):
        _, p = self.part1()
        with self.assertRaisesRegex(D.ContinueError, "not after"):
            D.dryrun(self.rb, "2b", "2c", None, self.kronos, self.repo, previous=p)
        bad = os.path.join(self.t, "old.json")
        json.dump({"range": ["2b", "2b"], "final_files_in_scratch": {}}, open(bad, "w"))
        with self.assertRaisesRegex(D.ContinueError, "not a continuable"):
            D.dryrun(self.rb, "2c", "2c", None, self.kronos, self.repo, previous=bad)

    def test_earlier_stop_is_carried(self):
        open(self.inst, "wb").write(b"unexpected\n")   # part 1 stops at 2b
        _, p = self.part1()
        out, _ = D.dryrun(self.rb, "2c", "2c", None, self.kronos, self.repo, previous=p)
        self.assertEqual(out["first_stop"], "2b")

    def test_cli_refusal_exit_2(self):
        out, p = self.part1()
        open(os.path.join(self.scratch, "kronos", list(out["final_files_in_scratch"])[0]), "wb").write(b"x")
        r = subprocess.run([sys.executable, TOOL, "--runbook", self.rb, "--first", "2c", "--last", "2c", "--kronos",
                            self.kronos, "--continue-from", p, "--no-compile"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("fail closed", r.stdout)


if __name__ == "__main__":
    unittest.main()
