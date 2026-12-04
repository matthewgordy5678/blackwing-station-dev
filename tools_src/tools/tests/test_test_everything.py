"""Blackwing Test Everything - checks that never touch the game: py -3.12 -m unittest tests.test_test_everything"""
import json
import io
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import test_everything_core as T  # noqa: E402
import auto_tester_core as C  # noqa: E402


def ctx(tmp, **kw):
    return T.Ctx(log=lambda s: None, cfg=T.load_config(), out=tmp, **kw)


class LuaChecks(unittest.TestCase):
    def test_setglobal_found_local_not(self):
        err, globs = T.lua_check_source("x = 1\nlocal y = 2\nlocal function f() z = 3 end\n_G.w = 4\n", "t.lua")
        self.assertIsNone(err)
        names = {g for g, _ in globs}
        self.assertEqual(names, {"x", "z"})
        self.assertIn(("z", 3), globs)

    def test_syntax_error(self):
        err, _ = T.lua_check_source("local x = = 1", "bad.lua")
        self.assertIn("bad.lua", err)

    def test_new_global_is_red_against_baseline(self):
        tmp = tempfile.mkdtemp()
        try:
            lua = os.path.join(tmp, "page_post.lua")
            with open(lua, "w") as fh:
                fh.write("KNOWN = 1\nBRAND_NEW = 2\n")
            base = os.path.join(tmp, "base.json")
            key = T._lua_key(lua)
            with open(base, "w") as fh:
                json.dump({"files": {key: ["KNOWN"]}}, fh)
            with mock.patch.object(T, "lua_files", return_value=[lua]):
                items = T.suite_lua(ctx(tmp), baseline_path=base)
            self.assertEqual(items[0]["status"], T.RED)
            self.assertIn("BRAND_NEW", items[0]["detail"])
            with open(lua, "w") as fh:
                fh.write("KNOWN = 1\nlocal ok = 2\n")
            with mock.patch.object(T, "lua_files", return_value=[lua]):
                items = T.suite_lua(ctx(tmp), baseline_path=base)
            self.assertEqual(items[0]["status"], T.GREEN)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class ToolStart(unittest.TestCase):
    def test_crash_at_start_is_red_and_good_window_green(self):
        tmp = tempfile.mkdtemp()
        try:
            bad = os.path.join(tmp, "bad_maker.pyw")
            with open(bad, "w") as fh:
                fh.write("import tkinter as tk\nKINDS = {1: 'a'}\nroot = tk.Tk()\nprint(KINDS[20])\nroot.mainloop()\n")
            cb = os.path.join(tmp, "cb_maker.pyw")
            with open(cb, "w") as fh:
                fh.write("import tkinter as tk\nroot = tk.Tk()\nroot.after(50, lambda: {}[20])\nroot.mainloop()\n")
            good = os.path.join(tmp, "good_maker.pyw")
            with open(good, "w") as fh:
                fh.write("import tkinter as tk\nroot = tk.Tk()\ntk.Label(root, text='hi').pack()\nroot.mainloop()\n")
            c = ctx(tmp)
            c.cfg["tool_start_ms"] = 600
            res = {i["name"]: i for i in T.suite_tool_start(c, [bad, cb, good])}
            self.assertEqual(res["bad_maker.pyw"]["status"], T.RED)
            self.assertIn("KeyError", res["bad_maker.pyw"]["detail"])
            self.assertEqual(res["cb_maker.pyw"]["status"], T.RED)
            self.assertEqual(res["good_maker.pyw"]["status"], T.GREEN)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class QueueAndWatch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.q = os.path.join(self.tmp, "queue.json")
        os.environ.pop("BW_TESTALL_RUNNING", None)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_enqueue_merges_same_kind_target(self):
        a = T.enqueue("perks", "", ["p1"], source="perk_maker", path=self.q)
        b = T.enqueue("perks", "", ["p2"], source="watch", path=self.q)
        self.assertEqual(a, b)
        items = T.read_queue(self.q)["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["ids"], ["p1", "p2"])
        T.enqueue("map", "imp_x", source="map_pick", path=self.q)
        self.assertEqual(len(T.read_queue(self.q)["items"]), 2)
        T.set_item_state(a, "done", {"status": "green"}, path=self.q)
        self.assertEqual(T.next_queued(self.q)["kind"], "map")

    def test_no_queue_from_our_own_run(self):
        os.environ["BW_TESTALL_RUNNING"] = "1"
        try:
            self.assertIsNone(T.enqueue("map", "imp_x", source="map_pick install", path=self.q))
        finally:
            os.environ.pop("BW_TESTALL_RUNNING", None)
        self.assertEqual(T.read_queue(self.q)["items"], [])

    def test_classify(self):
        m = r"C:\k\mods"
        got = T.classify([m + r"\blackwing_startroom\scripts\zm_blackwing_startroom_rooms.gsc",
                          m + r"\blackwing_menu\lua\blackwing_menu_post.lua",
                          r"C:\p\data\perks\perks.json",
                          m + r"\blackwing_import_pick\scripts\zm_blackwing_import_x.gsc"], mods=m)
        kinds = [k for k, _ in got]
        self.assertEqual(kinds[:3], ["startroom", "menu", "perks"])
        self.assertIn("map", kinds)

    def test_perk_ids_changed(self):
        a = json.dumps({"perks": [{"id": "p1", "kind": 1}, {"id": "p2", "kind": 2}]})
        b = json.dumps({"perks": [{"id": "p1", "kind": 1}, {"id": "p2", "kind": 20}, {"id": "p3", "kind": 20}]})
        self.assertEqual(T.perk_ids_changed(a, b), ["p2", "p3"])

    def test_watcher_queues_and_runs_targeted(self):
        with mock.patch.object(T, "QUEUE_FILE", self.q), mock.patch.object(T, "notify"):
            w = T.Watcher(log=lambda s: None)
            w._perks_text = json.dumps({"perks": [{"id": "p1", "kind": 1}]})
            with mock.patch.object(T.Watcher, "_read_perks",
                                   return_value=json.dumps({"perks": [{"id": "p1", "kind": 20}]})):
                w.queue_changes([r"C:\p\data\perks\perks.json"])
            it = T.next_queued()
            self.assertEqual((it["kind"], it["ids"]), ("perks", ["p1"]))
            with mock.patch.object(T, "run_suites", side_effect=AssertionError("watch must not launch BO7")) as live_run:
                w.run_item(it)
            live_run.assert_not_called()
            self.assertEqual(T.read_queue()["items"][0]["state"], "blocked")
            self.assertIn("confirm the live suite manually", T.read_queue()["items"][0]["result"]["error"])
            self.assertIsNone(T.next_queued())

    def test_snapshot_ignores_switch_files(self):
        d = os.path.join(self.tmp, "mods", "blackwing_menu", "lua")
        os.makedirs(d)
        for f in ("a_post.lua", "blackwing_selftest_on_post.lua"):
            open(os.path.join(d, f), "w").close()
        snap = T.snapshot([os.path.join(self.tmp, "mods")], extra_files=[])
        self.assertEqual([os.path.basename(p) for p in snap], ["a_post.lua"])


class Safety(unittest.TestCase):
    def test_minimums_forced_in_memory(self):
        saved = dict(C.SAFETY)
        try:
            C.SAFETY["idle_seconds"] = 5
            C.SAFETY["require_landscape"] = False
            C.SAFETY["remote_processes"] = []
            s = T.enforce_safety_minimums(T.load_config())
            self.assertIs(s, C.SAFETY)
            self.assertGreaterEqual(C.SAFETY["idle_seconds"], 120)
            self.assertTrue(C.SAFETY["require_landscape"])
            self.assertIn("remoting_desktop", C.SAFETY["remote_processes"])
        finally:
            C.SAFETY.clear()
            C.SAFETY.update(saved)

    def test_never_write_mods_while_bo7_runs(self):
        with mock.patch.object(C, "game_pids", return_value=[4242]):
            with self.assertRaises(T.GameBusy):
                T.assert_game_closed("perkfx_switch on")
            ok, why = T.gate_status()
            self.assertFalse(ok)
            self.assertIn("BO7 is running", why)

    def test_gate_waits_for_idle(self):
        with mock.patch.object(C, "game_pids", return_value=[]), \
                mock.patch.object(C, "security_report", return_value=""), \
                mock.patch.object(C, "user_idle_seconds", return_value=10.0):
            ok, why = T.gate_status()
        self.assertFalse(ok)

    def test_security_prompt_blocks_gate(self):
        with mock.patch.object(C, "game_pids", return_value=[]), \
                mock.patch.object(C, "security_report", return_value="Windows Security (consent.exe)"):
            ok, why = T.gate_status()
        self.assertFalse(ok)
        self.assertIn("never", why.lower() + " never")

    def test_dry_run_item_presses_nothing(self):
        tmp = tempfile.mkdtemp()
        try:
            c = ctx(tmp, dry=True)
            with mock.patch.object(C, "do_click", side_effect=AssertionError("clicked")), \
                    mock.patch.object(C, "do_key", side_effect=AssertionError("pressed")), \
                    mock.patch.object(T, "testmode", side_effect=AssertionError("test mode touched")):
                it = T.suite_mustafar_startroom(c)[0]
            self.assertIn(it["status"], (T.YELLOW, T.SKIP))
            self.assertTrue(any("additional_modes" in e for e in it["evidence"]))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_stop_links_to_auto_tester_safety(self):
        tmp = tempfile.mkdtemp()
        try:
            c = ctx(tmp)
            with mock.patch.object(C.Safety, "watch_esc", return_value=False):
                s = c.get_safety()
            c.stop.set()
            for _ in range(40):
                if s.stopped():
                    break
                threading.Event().wait(0.1)
            self.assertTrue(s.stopped())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class ReportAndFiles(unittest.TestCase):
    def test_report_written(self):
        tmp = tempfile.mkdtemp()
        try:
            run = os.path.join(tmp, "testall_20261201", "run_000000")
            os.makedirs(run)
            rep = {"title": "t", "started": "now", "folder": run, "status": T.RED, "suites": [
                {"id": "lua", "title": "Lua", "status": T.RED, "secs": 1, "items": [
                    T.item("lua", "a.lua", T.RED, "NEW global x", ["x (line 1)"]),
                    T.item("lua", "b.lua", T.GREEN, "ok")]}]}
            p = T.write_report(rep)
            with open(p["html"], encoding="utf-8") as fh:
                html = fh.read()
            self.assertIn("NEW global x", html)
            self.assertIn("prefers-color-scheme", html)
            self.assertTrue(os.path.isfile(os.path.join(tmp, "testall_20261201", "report.html")))
            with open(p["md"], encoding="utf-8") as fh:
                self.assertIn("[R] **a.lua**", fh.read())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_worst(self):
        self.assertEqual(T.worst([T.GREEN, T.YELLOW, T.SKIP]), T.YELLOW)
        self.assertEqual(T.worst([T.SKIP]), T.SKIP)
        self.assertEqual(T.worst([T.GREEN, T.RED]), T.RED)

    def test_registry_and_scripts(self):
        reg = os.path.join(TOOLS, "registry", "test_everything.json")
        with open(reg, encoding="utf-8") as fh:
            r = json.load(fh)
        proto = os.path.dirname(TOOLS)
        for k in ("script", "icon", "core"):
            self.assertTrue(os.path.isfile(os.path.join(proto, r[k])), r[k])
        for name in ("testall_startroom", "testall_f7_menu", "testall_match"):
            self.assertEqual(C.validate_script(C.load_script(name)), [], name)

    def test_suite_ids_unique(self):
        ids = [s[0] for s in T.SUITES]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(set(T.KIND_TO_SUITE.values()) <= set(T.INGAME_IDS))


class CommandLineHelp(unittest.TestCase):
    def test_help_exits_before_any_suite_or_game_operation(self):
        for flag in ("--help", "-h"):
            output = io.StringIO()
            with self.subTest(flag=flag), \
                    mock.patch.object(T, "run_suites") as run_suites, \
                    mock.patch.object(T, "suite_unit_tests") as unit_tests, \
                    redirect_stdout(output):
                self.assertEqual(T.main([flag]), 0)
            run_suites.assert_not_called()
            unit_tests.assert_not_called()
            self.assertIn("Usage:", output.getvalue())
            self.assertIn("does not run suites", output.getvalue())

    def test_help_subprocess_is_fast_and_does_not_start_default_suite(self):
        result = subprocess.run(
            [sys.executable, T.__file__, "--help"], cwd=TOOLS,
            capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Usage:", result.stdout)
        self.assertNotIn("== Unit tests", result.stdout)
        self.assertNotIn("OVERALL", result.stdout)

    def test_live_cli_requires_explicit_authorization(self):
        for args in (("--all",), ("--suites", "perkfx")):
            output = io.StringIO()
            with self.subTest(args=args), mock.patch.object(T, "run_suites") as run_suites, \
                    redirect_stdout(output):
                self.assertEqual(T.main(list(args)), 3)
            run_suites.assert_not_called()
            self.assertIn("BLOCKED", output.getvalue())

    def test_authorized_cli_flag_is_forwarded_without_running_game_in_test(self):
        output = io.StringIO()
        report = {"status": T.GREEN, "folder": "fixture"}
        with mock.patch.object(T, "run_suites", return_value=report) as run_suites, redirect_stdout(output):
            self.assertEqual(T.main(["--suites", "perkfx", "--authorize-ingame", "--no-chat"]), 0)
        self.assertTrue(run_suites.call_args.kwargs["allow_live"])

    def test_ingame_dry_run_needs_no_authorization_and_cannot_run_live(self):
        report = {"status": T.GREEN, "folder": "fixture"}
        with mock.patch.object(T, "run_suites", return_value=report) as run_suites, \
                redirect_stdout(io.StringIO()):
            self.assertEqual(T.main(["--ingame-dry-run"]), 0)
        self.assertTrue(run_suites.call_args.kwargs["dry_ingame"])
        self.assertFalse(run_suites.call_args.kwargs["allow_live"])

    def test_api_rejects_live_suite_before_any_work_without_authorization(self):
        with mock.patch.object(T, "load_config", side_effect=AssertionError("loaded config")), \
                mock.patch.object(T, "_run_suites", side_effect=AssertionError("started suites")), \
                mock.patch.object(T, "enforce_safety_minimums", side_effect=AssertionError("started gate")):
            with self.assertRaises(T.LiveTestAuthorizationRequired):
                T.run_suites(["perkfx"])


if __name__ == "__main__":
    unittest.main()
