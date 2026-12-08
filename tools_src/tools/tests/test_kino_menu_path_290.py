# owner: Claude 10 (KINO-MENU-PATH-290 / 290b, 2026-12-07)
"""KINO-MENU-PATH-290: the 12-07 21:01 kino_perf_ab run (screen 1920x1080) never reached Kino. Its three raw [x,y] menu clicks
(CUSTOM MAPS tab [504,218], group Black Ops 1 [200,398], Play Solo [230,400]) were written for 2560x1440 and are not scaled,
so the scaled "Kino row" click started stock Astra Malorum; the run failed 240 s later and BO7 stayed open.
Tested here: click "space": "points" (scaled like the named points, another screen shape refused), script key
"close_on_fail" (closes only the BO7 this run started, never after STOP), the 13 scripts with the raw Custom Maps clicks,
and the menu proof regexes against the real run folders (read-only, skipped when D:\\zm_bo7_logs is not there).
290b (Claude 9's 290 FAIL): a failed tasklist call is UNKNOWN, never "closed" or "already gone".
No game, no input: screen_size, game_pids(_checked), game_windows, close_window, kill_pid and the log are replaced; temp dirs.
Run from tools: py -3.12 -m unittest tests.test_kino_menu_path_290"""
import inspect
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import auto_tester_core as C  # noqa: E402

PID, OWNER_PID = 47232, 5150
SCRIPTS = ("kino_perf_ab", "kino_perf_ab_rc0", "kino_perf_ab_rc1", "kino_perf_ab_ring", "kino_perf_ab_spot",
           "kino_perf_ab_things", "kino_coll2b", "kino_coll2c", "kino_coll2d", "kino_unattended_152", "nacht_144_check",
           "own_map_photos_kino", "own_map_photos_nacht")
NACHT = ("nacht_144_check", "own_map_photos_nacht")
HAND = ("kino_coll2b", "kino_coll2c", "kino_coll2d", "own_map_photos_kino", "own_map_photos_nacht")
RUNS = Path(r"D:\zm_bo7_logs\autotest")
GOOD_RUNS = ("20261207_125111_kino_coll2d", "20261207_132411_kino_coll2d")   # Kino reached (hand step picked the row)
BAD_RUN = "20261207_210149_kino_perf_ab"                                      # the 290 run: zm_sat_ruby, never Kino


def screen(wh):
    return mock.patch.object(C, "screen_size", lambda: wh)


class PointsSpace(unittest.TestCase):
    def runner(self):
        return C.Runner({"name": "p290", "steps": []}, report=False)

    def test_scaled_to_1920(self):
        with screen((1920, 1080)):
            r = self.runner()
            self.assertEqual(r.point([504, 218], "points")[:2], (378, 164))
            self.assertEqual(r.point([200, 398], "points")[:2], (150, 298))
            self.assertEqual(r.point([230, 400], "points")[:2], (172, 300))
            # the same rule as the named points (scale_points), so a raw spot and a named spot stay together
            self.assertEqual(r.point("map_row_1")[:2], (300, 229))
            self.assertEqual(r.point([400, 305], "points")[:2], (300, 229))

    def test_same_screen_unchanged(self):
        with screen((2560, 1440)):
            self.assertEqual(self.runner().point([504, 218], "points")[:3], (504, 218, "points:[504,218]"))

    def test_other_shape_refused(self):
        with screen((1280, 1024)):
            r = self.runner()
            with self.assertRaises(C.StepFail) as cm:
                r.point([504, 218], "points")
            self.assertIn("another shape", str(cm.exception))

    def test_portrait_refused(self):
        with screen((1440, 2560)):
            with self.assertRaises(C.StepFail):
                self.runner().point([504, 218], "points")

    def test_plain_xy_still_unscaled(self):
        """legacy scripts keep their meaning: a plain [x,y] is screen pixels"""
        with screen((1920, 1080)):
            r = self.runner()
            self.assertEqual(r.point([504, 218])[:2], (504, 218))
            self.assertEqual(r.point([504, 218], "screen")[:2], (504, 218))

    def test_validate_space(self):
        ok = {"name": "v", "steps": [{"type": "click", "at": [1, 2], "space": "points"}]}
        bad = {"name": "v", "steps": [{"type": "click", "at": [1, 2], "space": "pts"}]}
        self.assertEqual(C.validate_script(ok), [])
        self.assertTrue(any("space must be" in p for p in C.validate_script(bad)))


class CloseOnFail(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="cof290_"))
        self.addCleanup(shutil.rmtree, self.t, True)
        self.log = self.t / "poi_reg.log"
        self.log.write_text("lobby: menu\n", encoding="utf-8")
        self.running = {PID, OWNER_PID}
        self.events = []
        self.honour_close = True
        self.tasklist_fails = lambda n: False     # n = the number of the tasklist call (1, 2, ...)
        self.tasklist_calls = 0

        def checked():
            self.tasklist_calls += 1
            return None if self.tasklist_fails(self.tasklist_calls) else sorted(self.running)

        def close_window(hwnd):
            self.events.append(("close", hwnd))
            if self.honour_close and hwnd == 11:
                self.running.discard(PID)

        def kill_pid(pid):
            self.events.append(("kill", pid))
            self.running.discard(pid)

        wins = lambda: [(11, PID, C.GAME_EXE, "BO7", (0, 0, 1920, 1080)),              # noqa: E731
                        (22, OWNER_PID, C.GAME_EXE, "BO7 owner", (0, 0, 800, 600))]
        for name, val in (("game_pids", lambda: sorted(self.running)), ("game_pids_checked", checked),
                          ("GONE_RECHECK_S", 0.0), ("game_windows", wins),
                          ("close_window", close_window), ("kill_pid", kill_pid), ("LOG_FILE", str(self.log)),
                          ("owner_session_reason", lambda *a, **k: None), ("live_auth_reason", lambda *a, **k: None),
                          ("preflight_problems", lambda *a, **k: []), ("EV", None)):
            p = mock.patch.object(C, name, val)
            p.start()
            self.addCleanup(p.stop)

    def run_script(self, steps, launched=PID, dry=False, final=None, stop_before=False, **keys):
        script = dict({"name": "cof290", "steps": steps, "finally": final or []}, **keys)
        r = C.Runner(script, folder=str(self.t / "run"), report=False, launch_authorized=True, dry=dry)
        r.safety.wait_input_ok = lambda *a, **k: None
        r.safety.check_security = lambda *a, **k: None
        r.safety.watch_esc = lambda *a, **k: False
        r.launched_pid = launched
        r.evidence_pid = launched
        one = r._one

        def traced(i, st, final=False):
            self.events.append(("finally" if final else "step", st.get("type")))
            return one(i, st, final)
        r._one = traced
        if stop_before:
            r.stop("owner STOP")
        res = r.run()
        summary = json.loads((self.t / "run" / "steps.json").read_text(encoding="utf-8"))
        return r, res, summary

    FAILSTEP = [{"type": "check_log", "regex": "Kino der Toten", "expect": "present", "from": "start"}]

    def test_fail_closes_only_the_launched_bo7(self):
        r, res, summary = self.run_script(self.FAILSTEP, close_on_fail=True, close_on_fail_s=5,
                                          final=[{"type": "mark"}])
        self.assertEqual(res, "FAIL")
        self.assertIn(("close", 11), self.events)
        self.assertNotIn(("close", 22), self.events)                         # the owner's BO7 window is never touched
        self.assertFalse(any(e[0] == "kill" for e in self.events))           # it closed by itself: no taskkill
        self.assertEqual(self.running, {OWNER_PID})
        self.assertLess(self.events.index(("close", 11)), self.events.index(("finally", "mark")))   # before finally
        self.assertIn("closed after the FAIL", summary["close_on_fail"])
        self.assertIsNotNone(r.game_end_t)
        self.assertIsNone(r.game_pid)

    def test_fail_kills_only_that_pid_when_close_is_ignored(self):
        self.honour_close = False
        t0 = time.time()
        _r, res, summary = self.run_script(self.FAILSTEP, close_on_fail=True, close_on_fail_s=1)
        self.assertEqual(res, "FAIL")
        self.assertEqual([e for e in self.events if e[0] == "kill"], [("kill", PID)])
        self.assertEqual(self.running, {OWNER_PID})
        self.assertIn("closed after the FAIL", summary["close_on_fail"])
        self.assertLess(time.time() - t0, 30)

    def test_still_running_is_reported(self):
        self.honour_close = False
        with mock.patch.object(C, "kill_pid", lambda pid: self.events.append(("kill", pid))):
            _r, res, summary = self.run_script(self.FAILSTEP, close_on_fail=True, close_on_fail_s=1)
        self.assertEqual(res, "FAIL")
        self.assertIn("STILL RUNNING", summary["close_on_fail"])

    def test_stopped_never_closes(self):
        _r, res, summary = self.run_script([{"type": "wait", "s": 1}], close_on_fail=True, stop_before=True)
        self.assertEqual(res, "STOPPED")
        self.assertFalse(any(e[0] in ("close", "kill") for e in self.events))
        self.assertIsNone(summary["close_on_fail"])
        self.assertEqual(self.running, {PID, OWNER_PID})

    def test_bo7_not_started_by_this_run_is_left(self):
        _r, res, summary = self.run_script(self.FAILSTEP, launched=None, close_on_fail=True)
        self.assertEqual(res, "FAIL")
        self.assertFalse(any(e[0] in ("close", "kill") for e in self.events))
        self.assertIn("did not start BO7", summary["close_on_fail"])
        self.assertEqual(self.running, {PID, OWNER_PID})

    def test_without_the_key_nothing_changes(self):
        for keys in ({}, {"close_on_fail": False}, {"close_on_fail": "yes"}):
            self.events.clear()
            _r, res, summary = self.run_script(self.FAILSTEP, **keys)
            self.assertEqual(res, "FAIL")
            self.assertFalse(any(e[0] in ("close", "kill") for e in self.events), keys)
            self.assertIsNone(summary["close_on_fail"])

    def test_pass_and_dry_never_close(self):
        self.log.write_text("k1 mod: native modes: start row 1 (section / Kino der Toten)\n", encoding="utf-8")
        _r, res, summary = self.run_script(self.FAILSTEP, close_on_fail=True)
        self.assertFalse(res.startswith("FAIL"))
        self.assertIsNone(summary["close_on_fail"])
        self.log.write_text("nothing\n", encoding="utf-8")
        _r, res, summary = self.run_script(self.FAILSTEP, close_on_fail=True, dry=True)
        self.assertFalse(any(e[0] in ("close", "kill") for e in self.events))
        self.assertIsNone(summary["close_on_fail"])

    def test_already_gone(self):
        self.running.discard(PID)
        _r, res, summary = self.run_script(self.FAILSTEP, close_on_fail=True)
        self.assertIn("already gone", summary["close_on_fail"])
        self.assertFalse(any(e[0] in ("close", "kill") for e in self.events))

    def test_stop_during_close_leaves_it(self):
        self.honour_close = False
        orig = C.Runner.sleep

        def sleep(self_, s):
            self_.stop("owner STOP while closing")
            return orig(self_, s)
        with mock.patch.object(C.Runner, "sleep", sleep):
            _r, res, summary = self.run_script(self.FAILSTEP, close_on_fail=True, close_on_fail_s=5)
        self.assertEqual(res, "FAIL")
        self.assertIn("left as it is", summary["close_on_fail"])
        self.assertFalse(any(e[0] == "kill" for e in self.events))

    def test_tasklist_fails_at_entry_is_unknown(self):
        """Claude 9 case A: tasklist fails when close_on_fail starts, BO7 still running"""
        self.tasklist_fails = lambda n: True
        r, res, summary = self.run_script(self.FAILSTEP, close_on_fail=True, close_on_fail_s=5)
        self.assertEqual(res, "FAIL")
        self.assertTrue(summary["close_on_fail"].startswith("UNKNOWN"), summary["close_on_fail"])
        self.assertNotIn("gone", summary["close_on_fail"].replace("not reported gone", ""))
        self.assertIsNone(r.game_end_t)                    # no end time for the 244 evidence
        self.assertFalse(any(e[0] in ("close", "kill") for e in self.events))
        self.assertEqual(self.running, {PID, OWNER_PID})

    def test_tasklist_fails_once_in_the_wait(self):
        """Claude 9 case B: one failed look inside the wait loop is not "closed"; BO7 ignores WM_CLOSE -> taskkill"""
        self.honour_close = False
        self.tasklist_fails = lambda n: n == 2         # 1 = entry look, 2 = first look in the wait
        _r, res, summary = self.run_script(self.FAILSTEP, close_on_fail=True, close_on_fail_s=2)
        self.assertEqual(res, "FAIL")
        self.assertEqual([e for e in self.events if e[0] == "kill"], [("kill", PID)])
        self.assertIn("closed after the FAIL", summary["close_on_fail"])
        self.assertEqual(self.running, {OWNER_PID})

    def test_tasklist_fails_after_kill_is_unknown(self):
        self.honour_close = False
        self.tasklist_fails = lambda n: any(e[0] == "kill" for e in self.events)
        _r, res, summary = self.run_script(self.FAILSTEP, close_on_fail=True, close_on_fail_s=1)
        self.assertTrue(summary["close_on_fail"].startswith("UNKNOWN"), summary["close_on_fail"])
        self.assertNotIn("closed after", summary["close_on_fail"])

    def test_empty_once_is_not_gone(self):
        """one empty tasklist answer while BO7 runs (the second look still sees it): not already gone"""
        seen = {"n": 0}
        real = sorted

        def flaky():
            seen["n"] += 1
            return [] if seen["n"] == 1 else real(self.running)
        with mock.patch.object(C, "game_pids_checked", flaky):
            _r, res, summary = self.run_script(self.FAILSTEP, close_on_fail=True, close_on_fail_s=5)
        self.assertIn("closed after the FAIL", summary["close_on_fail"])
        self.assertIn(("close", 11), self.events)

    def test_pending_stop_before_close(self):
        """a STOP already pending when close_on_fail starts: no WM_CLOSE at all"""
        script ={"name": "cof290", "steps": self.FAILSTEP, "close_on_fail": True}
        r = C.Runner(script, folder=str(self.t / "run"), report=False, launch_authorized=True)
        r.safety.wait_input_ok = lambda *a, **k: None
        r.safety.check_security = lambda *a, **k: None
        r.safety.watch_esc = lambda *a, **k: False
        r.launched_pid = PID
        orig = r._one

        def one(i, st, final=False):
            ok = orig(i, st, final)
            if not final:
                r.stop("owner STOP right after the failing step")
            return ok
        r._one = one
        self.assertEqual(r.run(), "FAIL")
        self.assertIn("owner STOP", r.close_on_fail_note)
        self.assertFalse(any(e[0] in ("close", "kill") for e in self.events))

    def test_launch_records_only_a_bo7_started_after_the_click(self):
        src = inspect.getsource(C.Runner.st_launch)
        self.assertRegex(src, r"remember_launched_pid\(ps\[0\]\)\s+if self\.game_pid_start is not None and "
                              r"self\.game_pid_start >= t0 - 2:\s+self\.launched_pid = ps\[0\]")
        self.assertIsNone(C.Runner({"name": "x", "steps": []}, report=False).launched_pid)


class TasklistChecked(unittest.TestCase):
    def run_with(self, result=None, exc=None):
        def fake(*a, **k):
            if exc:
                raise exc
            return result
        with mock.patch.object(C.subprocess, "run", fake):
            return C.game_pids_checked(), C.game_pids()

    def test_error_is_none_but_game_pids_stays_a_list(self):
        import subprocess
        self.assertEqual(self.run_with(exc=subprocess.TimeoutExpired("tasklist", 20)), (None, []))
        self.assertEqual(self.run_with(exc=OSError("no tasklist")), (None, []))
        bad = subprocess.CompletedProcess([], 1, stdout="", stderr="ERROR")
        self.assertEqual(self.run_with(bad), (None, []))

    def test_answers(self):
        import subprocess
        out = '"%s","47232","Console","1","7,970,388 K"\n' % C.GAME_EXE
        self.assertEqual(self.run_with(subprocess.CompletedProcess([], 0, stdout=out)), ([47232], [47232]))
        none = subprocess.CompletedProcess([], 0, stdout="INFO: No tasks are running which match the specified criteria.\n")
        self.assertEqual(self.run_with(none), ([], []))

    def test_validate_keys(self):
        base = {"name": "v", "steps": []}
        self.assertEqual(C.validate_script(dict(base, close_on_fail=True, close_on_fail_s=40)), [])
        self.assertTrue(C.validate_script(dict(base, close_on_fail="yes")))
        self.assertTrue(C.validate_script(dict(base, close_on_fail_s=1)))
        self.assertTrue(C.validate_script(dict(base, close_on_fail_s=True)))
        self.assertTrue(C.validate_script(dict(base, close_on_fail_s="40")))


def proof_steps(script):
    return [s for s in script["steps"] if s["type"] == "wait_log" and "native modes" in s["regex"]]


class KinoScripts(unittest.TestCase):
    def test_scripts(self):
        for name in SCRIPTS:
            sc = C.load_script(name)
            self.assertEqual(C.validate_script(sc), [], name)
            self.assertIs(sc.get("close_on_fail"), True, name)
            st = sc["steps"]
            raw = [s for s in st if s["type"] == "click" and isinstance(s["at"], list)]
            group = "map group World at War" if name in NACHT else "map group Black Ops 1"
            self.assertEqual([s["label"] for s in raw], ["CUSTOM MAPS tab", group, "Play Solo"], name)
            self.assertTrue(all(s.get("space") == "points" for s in raw), name)
            labels = [s.get("label") for s in st]
            i_tab, i_group = labels.index("CUSTOM MAPS tab"), labels.index(group)
            proofs = proof_steps(sc)
            self.assertEqual(len(proofs), 3, name)
            where = [st.index(p) for p in proofs]
            self.assertTrue(i_tab < where[0] < i_group, name)                # groups list proven before the group click
            own, ref = ("zm_prototype", "maps_waw") if name in NACHT else ("zm_theater", "maps_bo1")
            self.assertIn(ref, proofs[0]["regex"], name)
            self.assertIn("bwown=" + own, proofs[1]["regex"], name)
            if name in HAND:   # the row is picked in a hand step: proven right after it
                i_hand = [s["type"] for s in st].index("hand")
                self.assertEqual(where[1:], [i_hand + 1, i_hand + 2], name)
            else:              # a scripted row click: proven before Ready Up
                i_row = [i for i, x in enumerate(labels) if x and x.endswith(" row (list slot 0)")
                         or x == "Nacht row (list slot 0, ASSUMED)"][0]
                self.assertTrue(i_row < where[1] < where[2] < labels.index("Ready Up"), name)
            self.assertTrue(all(p.get("from") == "mark" for p in proofs), name)
            self.assertLess(labels.index("log mark"), i_tab, name)
            # 290c (Claude 8): the "menu rows" line is logged once per BO7 session, so each script starts a fresh BO7
            launches = [s for s in st if s["type"] == "launch"]
            self.assertEqual(len(launches), 1, name)
            self.assertEqual(launches[0].get("if_running"), "fail", name)
            self.assertLess(st.index(launches[0]), labels.index("log mark"), name)

    def test_row_regex_is_our_own_map_row_only(self):
        """1000002198/2199 is the other Kino (kino_real, bwkino): it must not prove our own Kino"""
        kino = re.compile(proof_steps(C.load_script("kino_perf_ab"))[2]["regex"])
        nacht = re.compile(proof_steps(C.load_script("nacht_144_check"))[2]["regex"])
        pre = "k1 mod: native modes: start row "
        self.assertTrue(kino.search(pre + "1000002100 (section / Kino der Toten) -> launch 58 on zm_sat_firefly"))
        self.assertTrue(kino.search(pre + "1000002002 (section / Kino der Toten) -> launch 58 on zm_sat_firefly"))  # 290c
        self.assertFalse(kino.search(pre + "1000002199 (section / Kino der Toten) -> launch 58 on zm_sat_firefly"))
        self.assertFalse(kino.search(pre + "1000002085 (section / Kino der Toten) -> launch 58 on zm_sat_firefly"))
        self.assertFalse(kino.search(pre + "1000002198 (section / Kino der Toten) -> launch 58 on zm_sat_firefly"))
        self.assertFalse(kino.search(pre + "1000000506 (section / Kino der Toten (Hybrid) -> launch 1"))
        # Nacht: the same lua format (log("start row " .. r.id .. " (" .. "section" .. " / " .. r.title ..)), not seen live
        self.assertTrue(nacht.search(pre + "1000002102 (section / Nacht der Untoten) -> launch 58 on zm_sat_ruby"))
        self.assertTrue(nacht.search(pre + "1000002000 (section / Nacht der Untoten) -> launch 58 on zm_sat_ruby"))  # 290c
        self.assertFalse(nacht.search(pre + "1000002100 (section / Kino der Toten) -> launch 58 on zm_sat_firefly"))
        own = re.compile(proof_steps(C.load_script("nacht_144_check"))[1]["regex"])
        self.assertTrue(own.search("k1 mod: native modes: own map: handoff bwown=zm_prototype (read back ok)"))
        self.assertFalse(own.search("k1 mod: native modes: own map: handoff bwown=zm_prototype (read back FAIL)"))
        self.assertFalse(own.search("k1 mod: native modes: own map: handoff bwown=zm_theater (read back ok)"))


def mark_of(folder):
    m = re.search(r"log mark at byte (\d+)", (folder / "run.txt").read_text(encoding="utf-8", errors="replace"))
    return int(m.group(1))


def lines_after_mark(folder):
    with open(folder / "poi_reg.log", "rb") as fh:
        fh.seek(mark_of(folder))
        return fh.read().decode("utf-8", "replace").splitlines()


@unittest.skipUnless(all((RUNS / d / "poi_reg.log").is_file() for d in GOOD_RUNS + (BAD_RUN,)), "run folders not here")
class RealRuns(unittest.TestCase):
    """the regexes in kino_perf_ab.json, against the real logs after each run's own log mark (read-only)"""

    def proofs(self, name="kino_perf_ab"):
        return [re.compile(s["regex"]) for s in proof_steps(C.load_script(name))]

    def test_good_runs_show_all_three(self):
        for name in (n for n in SCRIPTS if n not in NACHT):
            for d in GOOD_RUNS:
                lines = lines_after_mark(RUNS / d)
                for rx in self.proofs(name):
                    self.assertTrue(any(rx.search(ln) for ln in lines), (name, d, rx.pattern))

    def test_failed_run_shows_none(self):
        lines = lines_after_mark(RUNS / BAD_RUN)
        self.assertTrue(any("Select Match has 4 tabs now" in ln for ln in lines))   # the scaled clicks did land
        for name in SCRIPTS:
            for rx in self.proofs(name):
                self.assertFalse(any(rx.search(ln) for ln in lines), (name, rx.pattern))

    def test_kino_runs_are_not_nacht(self):
        """the Nacht own-map and row proofs do not match a Kino run (the groups-list line has every group)"""
        lines = lines_after_mark(RUNS / GOOD_RUNS[1])
        rows, own, row = self.proofs("nacht_144_check")
        self.assertTrue(any(rows.search(ln) for ln in lines))
        self.assertFalse(any(own.search(ln) for ln in lines))
        self.assertFalse(any(row.search(ln) for ln in lines))

    def test_failed_run_would_stop_at_the_groups_list(self):
        """the first proof after the CUSTOM MAPS tab click is the step that now fails (about 20 s in, not 240 s after the
        match started), and the run was at 1920x1080 where points-space clicks are scaled"""
        txt = (RUNS / BAD_RUN / "run.txt").read_text(encoding="utf-8", errors="replace")
        self.assertIn("CUSTOM MAPS tab: clicked [504,218] at (504,218)", txt)
        with screen((1920, 1080)):
            self.assertEqual(C.Runner({"name": "x", "steps": []}, report=False).point([504, 218], "points")[:2],
                             (378, 164))


if __name__ == "__main__":
    unittest.main()
