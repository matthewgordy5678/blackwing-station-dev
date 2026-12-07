"""Tests for tools/bw_runbook_dryrun.py (Claude 2, 2026-12-07, CHAIN-DRYRUN-030). Synthetic runbook + temp folders only."""
import hashlib
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bw_runbook_dryrun as D  # noqa: E402


def h(b):
    return hashlib.sha256(b).hexdigest().upper()


A, B, C = b"installed v1\n", b"staged v2\n", b"staged v3\n"

STEP = '''## {key}. step {key}

Only with BO7 closed:
```
$inst = "{kronos}\\mods\\m\\scripts\\x.gsc"
if (Get-Process -Name "*cod*" -ErrorAction SilentlyContinue) {{ throw "BO7 is running - stop" }}
if ((Get-FileHash $inst -Algorithm SHA256).Hash -ne "{want}") {{ throw "changed - stop" }}
Copy-Item $inst "data\\backups\\x.gsc.pre_{key}"
Copy-Item "staged\\{src}\\x.gsc" $inst
(Get-FileHash $inst -Algorithm SHA256).Hash   # expect {expect}
```
Rollback (BO7 closed):
```
Copy-Item "data\\backups\\x.gsc.pre_{key}" $inst
```
'''


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="bwrd_test_")
        self.kronos = os.path.join(self.t, "kronos")
        self.repo = os.path.join(self.t, "repo")
        os.makedirs(os.path.join(self.kronos, "mods", "m", "scripts"))
        self.inst = os.path.join(self.kronos, "mods", "m", "scripts", "x.gsc")
        open(self.inst, "wb").write(A)
        for name, data in (("s2", B), ("s3", C)):
            os.makedirs(os.path.join(self.repo, "staged", name))
            open(os.path.join(self.repo, "staged", name, "x.gsc"), "wb").write(data)

    def book(self, steps):
        p = os.path.join(self.t, "rb.md")
        text = "# runbook\n\n" + "".join(steps) + "## 3. next\n"
        open(p, "w", encoding="utf-8").write(text)
        return p

    def step(self, key, want, src, expect):
        return STEP.format(key=key, kronos=self.kronos, want=want, src=src, expect=expect)

    def run_(self, steps, first="2b", last="2z"):
        out, _ = D.dryrun(self.book(steps), first, last, os.path.join(self.t, "scratch"), self.kronos, self.repo)
        return out

    def test_chain_ok_and_kronos_untouched(self):
        out = self.run_([self.step("2b", h(A), "s2", h(B)),
                         "## 2c. prepared, nothing to copy\n\ntext only\n\n",
                         self.step("2d", h(B), "s3", h(C)[:8] + "...")])
        self.assertIsNone(out["first_stop"], out)
        self.assertEqual([s["status"][:2] for s in out["steps"]], ["OK", "no", "OK"])
        self.assertEqual(open(self.inst, "rb").read(), A)          # the real file is never written
        self.assertEqual(list(out["final_files_in_scratch"].values()), [h(C)])
        self.assertFalse(os.path.exists(os.path.join(self.repo, "data")))   # backups went to scratch

    def test_guard_mismatch_stops(self):
        out = self.run_([self.step("2b", h(A), "s2", h(B)), self.step("2c", h(A), "s3", h(C))])
        self.assertEqual(out["first_stop"], "2c")
        self.assertIn("guard", out["steps"][1]["problems"][0])

    def test_wrong_expect_and_missing_source(self):
        out = self.run_([self.step("2b", h(A), "s2", h(C)), self.step("2c", h(B), "nope", h(C))])
        self.assertEqual(out["stopping_steps"], ["2b", "2c"])
        self.assertIn("end hash", out["steps"][0]["problems"][0])
        self.assertTrue(any("missing" in p for p in out["steps"][1]["problems"]))

    def test_rollback_block_ignored_and_range(self):
        out = self.run_([self.step("2b", h(A), "s2", h(B)), self.step("2c", h(B), "s3", h(C))], first="2c", last="2c")
        self.assertEqual([s["step"] for s in out["steps"]], ["2c"])
        self.assertEqual(out["first_stop"], "2c")                   # 2c alone starts from the installed v1

    def test_skip_header_and_letter_order(self):
        skip = self.step("2c", h(A), "s3", h(C)).replace("## 2c. step 2c", "## 2c. SKIP - old step")
        out = self.run_([self.step("2d", h(B), "s3", h(C)), skip, self.step("2b", h(A), "s2", h(B))])
        self.assertEqual([s["step"] for s in out["steps"]], ["2b", "2c", "2d"])   # letter order, not file order
        self.assertTrue(out["steps"][1]["status"].startswith("SKIP"))
        self.assertIsNone(out["first_stop"], out)

    def test_gsc_gscc_pair_step(self):
        """runbook 2l / 2q form: $m variable, 4 guards, 2 backups, 2 installs, one 2-file end check"""
        comp = os.path.join(self.kronos, "mods", "m", "scripts", "compiled")
        os.makedirs(comp)
        open(os.path.join(comp, "x.gscc"), "wb").write(b"compiled v1\n")
        open(os.path.join(self.repo, "staged", "s2", "x.gscc"), "wb").write(b"compiled v2\n")
        g1, g2 = h(b"compiled v1\n"), h(b"compiled v2\n")
        pair = ('## 2b. pair\n\nOnly with BO7 closed:\n```\n'
                '$m = "{k}\\mods\\m\\scripts"\n'
                'if ((Get-FileHash "$m\\x.gsc" -Algorithm SHA256).Hash -ne "{a}") {{ throw "x" }}\n'
                'if ((Get-FileHash "$m\\compiled\\x.gscc" -Algorithm SHA256).Hash -ne "{g1}") {{ throw "x" }}\n'
                'if ((Get-FileHash "staged\\s2\\x.gscc" -Algorithm SHA256).Hash -ne "{g2}") {{ throw "x" }}\n'
                'Copy-Item "$m\\x.gsc" "data\\backups\\x.gsc.pre"\n'
                'Copy-Item "$m\\compiled\\x.gscc" "data\\backups\\x.gscc.pre"\n'
                'Copy-Item "staged\\s2\\x.gsc" "$m\\x.gsc"\n'
                'Copy-Item "staged\\s2\\x.gscc" "$m\\compiled\\x.gscc"\n'
                '(Get-FileHash "$m\\x.gsc","$m\\compiled\\x.gscc" -Algorithm SHA256).Hash   # expect {b} and {g2}\n'
                '```\n').format(k=self.kronos, a=h(A), g1=g1, g2=g2, b=h(B))
        out = self.run_([pair])
        self.assertIsNone(out["first_stop"], out)
        s = out["steps"][0]
        self.assertEqual((len(s["guards"]), len(s["copies"]), len(s["expect"])), (3, 4, 2))
        self.assertEqual(sorted(out["final_files_in_scratch"].values()), sorted([h(B), g2]))
        self.assertEqual(open(os.path.join(comp, "x.gscc"), "rb").read(), b"compiled v1\n")   # real file untouched
        bad = self.run_([pair.replace(g1, h(b"other"))])                                    # installed .gscc guard
        self.assertEqual(bad["first_stop"], "2b")

    def test_touch_line(self):
        """RUNBOOK-CHAIN-047: (Get-Item $inst).LastWriteTime = Get-Date after the copy; scratch file touched, real not"""
        os.utime(self.inst, (1000000000, 1000000000))
        st = self.step("2b", h(A), "s2", h(B)).replace(
            '$inst\n(Get-FileHash', '$inst\n(Get-Item $inst).LastWriteTime = Get-Date\n(Get-FileHash', 1)
        self.assertIn("LastWriteTime", st)
        out = self.run_([st])
        self.assertIsNone(out["first_stop"], out)
        t = out["steps"][0]["touches"]
        self.assertEqual((len(t), t[0]["ok"], t[0]["install"]), (1, True, True))
        self.assertEqual(int(os.path.getmtime(self.inst)), 1000000000)            # the real file is untouched
        scratch_file = next(iter(out["final_files_in_scratch"]))
        sp = os.path.join(out["scratch"], "kronos", scratch_file)
        self.assertGreater(os.path.getmtime(sp), 1000000000 + 10 ** 8)              # the scratch copy got "now"

    def test_already_installed_is_not_a_stop(self):
        open(self.inst, "wb").write(B)                                   # step 2b already done by hand
        out = self.run_([self.step("2b", h(A), "s2", h(B)), self.step("2c", h(B), "s3", h(C))])
        self.assertIsNone(out["first_stop"], out)
        self.assertTrue(out["steps"][0]["status"].startswith("ALREADY"))
        self.assertEqual(out["steps"][1]["status"], "OK")
        open(self.inst, "wb").write(b"something else\n")                 # neither before nor after: still a stop
        out = self.run_([self.step("2b", h(A), "s2", h(B))])
        self.assertEqual(out["first_stop"], "2b")

    def test_digit_suffix_step_and_order(self):
        """Claude 5 / Claude 1 12-07: '## 2y2.' was invisible to the step regex"""
        self.assertLess(D.order("2y"), D.order("2y2"))
        self.assertLess(D.order("2y2"), D.order("2z"))
        self.assertLess(D.order("2z"), D.order("2aa"))
        out = self.run_([self.step("2y2", h(B), "s3", h(C)), self.step("2y", h(A), "s2", h(B))], first="2y", last="2z")
        self.assertEqual([s["step"] for s in out["steps"]], ["2y", "2y2"])
        self.assertIsNone(out["first_stop"], out)

    def test_hash_lines_without_algorithm_are_checked(self):
        """Get-FileHash defaults to SHA256: a guard without '-Algorithm SHA256' must still be checked, not ignored"""
        st = self.step("2b", h(A), "s2", h(B)).replace(" -Algorithm SHA256", "")
        out = self.run_([st])
        s = out["steps"][0]
        self.assertEqual((len(s["guards"]), len(s["expect"]), s["status"]), (1, 1, "OK"))
        bad = self.run_([self.step("2b", h(C), "s2", h(B)).replace(" -Algorithm SHA256", "")])
        self.assertEqual(bad["first_stop"], "2b")                    # a wrong guard now stops

    def test_unchecked_install_is_a_stop(self):
        st = self.step("2b", h(A), "s2", h(B))
        no_guard = "\n".join(l for l in st.split("\n") if not l.startswith("if ((Get-FileHash"))
        self.assertEqual(self.run_([no_guard])["first_stop"], "2b")
        no_end = "\n".join(l for l in st.split("\n") if not l.startswith("(Get-FileHash"))
        self.assertEqual(self.run_([no_end])["first_stop"], "2b")
        md5 = st.replace("$inst -Algorithm SHA256).Hash   #", "$inst -Algorithm MD5).Hash   #")
        out = self.run_([md5])
        self.assertTrue(any("algorithm" in p for p in out["steps"][0]["problems"]), out)
        odd = st.replace("(Get-FileHash $inst -Algorithm SHA256).Hash   # expect",
                         "Get-FileHash $inst | Select Hash   # expect")
        out = self.run_([odd])
        self.assertTrue(any("not understood" in p for p in out["steps"][0]["problems"]), out)

    def test_repo_relative_copy_target_stays_in_scratch(self):
        """12-07 (2v2 perks.json): a Copy-Item TO a repo path must not write the real repo"""
        os.makedirs(os.path.join(self.repo, "data", "perks"))
        real = os.path.join(self.repo, "data", "perks", "y.json")
        open(real, "wb").write(A)
        st = self.step("2b", h(A), "s2", h(B)).replace(
            '(Get-FileHash $inst -Algorithm SHA256).Hash   # expect',
            'Copy-Item "staged\\s3\\x.gsc" "data\\perks\\y.json"\n'
            '(Get-FileHash "data\\perks\\y.json" -Algorithm SHA256).Hash   # expect %s\n'
            '(Get-FileHash $inst -Algorithm SHA256).Hash   # expect' % h(C), 1)
        out = self.run_([st])
        self.assertIsNone(out["first_stop"], out)
        self.assertEqual(len(out["steps"][0]["expect"]), 2)
        self.assertEqual(open(real, "rb").read(), A)                       # the real repo file is untouched
        self.assertTrue(os.path.isfile(os.path.join(out["scratch"], "repo_writes", "data", "perks", "y.json")))

    def test_touch_missing_file_stops(self):
        st = self.step("2b", h(A), "s2", h(B)).replace(
            '$inst\n(Get-FileHash', '$inst\n(Get-Item "$inst.nope").LastWriteTime = Get-Date\n(Get-FileHash', 1)
        out = self.run_([st])
        self.assertEqual(out["first_stop"], "2b")
        self.assertTrue(any("touch" in p for p in out["steps"][0]["problems"]))


if __name__ == "__main__":
    unittest.main()
