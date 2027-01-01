"""Offline packaging regressions. No installed app, real packager or game is started."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import build_all_exes as builder
import build_extra_exes as extra
import bw_exe_build as guard
import bw_resource_guard as resources
import maintenance_recovery as recovery
import release_platform as release
import studio_health as health
import tool_upgrade_tracker as tracker
import verify_exes_and_drive as drive


class Fixture(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.out = self.root / "output"
        self.script = self.root / "demo.py"
        self.script.write_text("pass\n", encoding="utf-8")
        self.entry = {"id": "demo", "exe_name": "Demo", "script": str(self.script)}
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stdout = self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))

    def patch(self, obj, name, **kw):
        return self.stack.enter_context(mock.patch.object(obj, name, **kw))


class Planning(Fixture):
    def test_root_helper_is_included_and_precedence_is_stable(self):
        tools = self.root / "tools"
        tools.mkdir()
        for name in ("bw_paths.py", "bw_ui.py", "bw_ui_art.py"):
            (tools / name).write_text("pass\n", encoding="utf-8")
        helper = self.root / "custom_tab.py"
        helper.write_text("import side_module\n", encoding="utf-8")
        side = self.root / "side_module.py"
        side.write_text("x = 1\n", encoding="utf-8")
        self.patch(builder, "ROOT", new=str(self.root))
        self.patch(builder, "TOOLS", new=str(tools))
        entry = dict(self.entry, helpers=["custom_tab.py"])
        plan = builder.plan(entry)
        self.assertFalse(plan["missing"])
        self.assertIn((str(helper), "."), plan["datas"])
        self.assertIn("custom_tab", plan["hidden"])
        self.assertIn(str(self.root), plan["python_paths"])
        self.assertIn(str(side), builder.source_files(entry, plan))
        sibling = tools / helper.name
        sibling.write_text("pass\n", encoding="utf-8")
        self.assertEqual(builder.helper_path(helper.name), str(sibling))
        self.assertEqual(builder.helper_path("tools/" + helper.name), str(sibling))
        self.assertEqual(builder.helper_path(str(helper)), str(helper))

    def test_build_maintenance_selects_the_preflight_regressions_for_each_entry_point(self):
        tests = self.root / "tools" / "tests"
        tests.mkdir(parents=True)
        for name in ("test_exe_preflight.py", "test_other.py", "test_studio_health.py"):
            (tests / name).write_text("pass\n", encoding="utf-8")
        with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")):
            for changed in ("studio_health.pyw", "build_model_viewer_exe.ps1", "build_model_viewer_exe.bat",
                            "build_exe.bat", "bw_acts_lock.py", "verify_exes_and_drive.py", "maintenance_recovery.py"):
                with self.subTest(changed=changed):
                    result = recovery.run_relevant_tests(self.root, changed_files=[changed])
                    names = [Path(p).name for p in result["tests"]]
                    self.assertIn("test_exe_preflight.py", names)
                    self.assertNotIn("test_other.py", names)

    def test_empty_selection_never_means_every_exe(self):
        with mock.patch.object(builder, "plan") as plan:
            self.assertNotEqual(builder.main(["--only", "", "--dry-run"], entries=[self.entry]), 0)
            self.assertNotEqual(release.main(["audit", "--only", ""]), 0)
            plan.assert_not_called()

    def test_hold_is_checked_before_preparing_or_running_a_real_build(self):
        self.patch(builder, "load_registry", return_value=[self.entry])
        self.patch(builder, "has_module", return_value=True)
        self.patch(builder, "sm", new=None)
        self.patch(builder, "lock_busy", return_value=[])
        self.patch(builder, "preflight", create=True, return_value={"ok": False, "reasons": ["Gaming Mode"]})
        self.patch(builder, "source_files", return_value=[str(self.script)])
        run = self.patch(subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "fixture"))
        rc = builder.main(["--out", str(self.out), "--jobs", "4", "--no-smoke", "--ignore-locks"])
        run.assert_not_called()
        self.assertEqual(rc, 75)
        self.assertFalse(self.out.exists())
        self.assertIn("Gaming Mode", self.stdout.getvalue())

    def test_extra_builder_cannot_write_over_the_previous_exe_when_blocked(self):
        self.out.mkdir()
        published = self.out / "Demo.exe"
        published.write_bytes(b"old")
        self.patch(extra, "DIST", new=str(self.out))
        self.patch(extra, "EXTRA", new=[("Demo", str(self.script))])
        self.patch(builder, "has_module", return_value=True)
        self.patch(extra, "preflight", create=True, return_value={"ok": False, "reasons": ["disk"]})
        self.patch(tempfile, "mkdtemp", return_value=str(self.root / "output"))
        run = self.patch(subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "fixture"))
        rc = extra.main([])
        run.assert_not_called()
        self.assertNotEqual(rc, 0)
        self.assertEqual(published.read_bytes(), b"old")

    def test_dry_run_never_creates_output_or_temp_tree(self):
        self.patch(builder, "load_registry", return_value=[self.entry])
        self.patch(extra, "EXTRA", new=[("Demo", str(self.script))])
        self.patch(builder, "lock_busy", return_value=[])
        with mock.patch.object(tempfile, "mkdtemp", side_effect=AssertionError("created scratch directory")):
            self.assertEqual(builder.main(["--only", "demo", "--dry-run", "--out", str(self.out)]), 0)
            self.assertEqual(extra.main(["--dry-run", "--only", extra.EXTRA[0][0]]), 0)
        self.assertFalse(self.out.exists())
        self.assertIn("PyInstaller", self.stdout.getvalue())

    def test_model_viewer_shortcuts_check_before_imports_or_self_test(self):
        for extension in ("bat", "ps1"):
            script = (TOOLS / ("build_model_viewer_exe." + extension)).read_text(encoding="utf-8")
            with self.subTest(extension=extension):
                check = script.index("build_all_exes.py --check --only model_viewer")
                self.assertLess(check, script.index("import numpy, PIL, PyInstaller"))
                self.assertLess(check, script.index("model_viewer_core.py check"))
                self.assertIn("75", script[check:])

    def test_frozen_health_cannot_infer_workbench_dependencies_from_its_own_bundle(self):
        self.patch(sys, "frozen", create=True, new=True)
        self.patch(builder.guard, "preflight", return_value={"ok": True, "reasons": [], "volumes": []})
        check = self.patch(builder, "has_module", return_value=False)
        report = health.build_readiness()
        check.assert_not_called()
        self.assertTrue(report["ok"])
        self.assertIn("PyInstaller", report["environment_note"])

    def test_edit_lock_is_shown_in_preview_and_blocks_packaging(self):
        self.patch(builder, "load_registry", return_value=[self.entry])
        self.patch(builder, "lock_busy", return_value=["demo.py (another editor)"])
        self.patch(builder, "preflight", side_effect=lambda out: {"ok": True, "work": str(self.root), "reasons": []})
        self.patch(builder.sm, "check_space_before_build")
        self.patch(builder.sm, "require_space")
        launch = self.patch(guard, "run", side_effect=AssertionError("attempted build"))
        args = ["--only", "demo", "--out", str(self.out)]
        self.assertEqual(builder.main(args + ["--check"]), 75)
        self.assertEqual(builder.main(args + ["--dry-run"]), 0)
        self.assertIn("Preview only", self.stdout.getvalue())
        self.assertIn("PyInstaller", self.stdout.getvalue())
        self.assertFalse(self.out.exists())
        self.assertEqual(builder.main(args), 1)
        launch.assert_not_called()

    def test_second_id_selects_one_exe_and_includes_its_inputs(self):
        registry = self.root / "registry"
        registry.mkdir()
        other = self.root / "other.py"
        other.write_text("pass\n", encoding="utf-8")
        alias = dict(self.entry, id="night", helpers=[str(other)], core=str(other))
        for name, entry in (("a", self.entry), ("b", alias)):
            (registry / (name + ".json")).write_text(json.dumps(entry), encoding="utf-8")
        self.patch(builder, "REGISTRY", new=str(registry))
        self.patch(builder, "EXTRA", new=[])
        entries = builder.load_registry()
        self.assertEqual(len(entries), 1)
        self.assertEqual(builder.main(["--only", "NIGHT", "--list"]), 0)
        paths = [s for s, _ in builder.plan(entries[0])["datas"]]
        self.assertEqual(paths.count(str(other)), 1)

    def test_overnight_files_are_actually_in_the_auto_tester_plan(self):
        entries = [e for e in builder.load_registry() if e["id"] == "auto_tester"]
        if not entries:
            self.skipTest("requires the local tester registry")
        plan = builder.plan(entries[0])
        names = {Path(s).name for s, _ in plan["datas"]}
        self.assertTrue({"overnight_tester.py", "overnight_all_maps.json", "wall_pieces_all_hosts.json",
                         "wall_piece_check.py", "map_live_results.py"} <= names, names)

    def test_smoke_marker_with_crash_is_a_failure(self):
        self.patch(subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "BW_EXE_OK\n", "crash"))
        self.assertFalse(builder.smoke("fixture.exe")[0])

    def test_missing_extra_id_is_not_a_success(self):
        self.patch(tempfile, "mkdtemp", return_value=str(self.root))
        self.assertNotEqual(extra.main(["--only", "no-such-exe", "--dry-run"]), 0)


class ReleaseEvidence(Fixture):
    def setUp(self):
        super().setUp()
        self.out.mkdir()
        self.exe = self.out / "Demo.exe"
        self.exe.write_bytes(b"previous")
        self.sha = hashlib.sha256(self.exe.read_bytes()).hexdigest()
        self.audit_row = dict(self.entry, exe=str(self.exe), outdated=True, changed=["demo.py"], sha256=self.sha)
        self.audit = self.patch(release, "audit", return_value={"rows": [self.audit_row]})
        self.original_close = release.close_running
        self.close = self.patch(release, "close_running", return_value=[])
        self.original_running = release.running_pids
        self.running = self.patch(release, "running_pids", return_value=[])
        self.process = self.patch(subprocess, "run", return_value=subprocess.CompletedProcess([], 75, "", "held"))
        self.stale = {"tools": [dict(self.entry, status="built", smoke="ok", sha256=self.sha)]}
        self.report = self.out / "build_report.json"
        self.report.write_text(json.dumps(self.stale), encoding="utf-8")

    def rebuild(self):
        return release.rebuild_outdated(exe_dir=str(self.out), evidence_dir=str(self.root / "evidence"))

    def test_failed_child_never_reuses_previous_success(self):
        with mock.patch.object(builder, "preflight", create=True, return_value={"ok": True, "reasons": []}):
            row = self.rebuild()[0]
        self.assertNotEqual(row["status"], "built")
        self.assertFalse(row.get("sha256"))
        self.assertFalse(row.get("smoke"))
        self.close.assert_not_called()

    def test_blocked_rebuild_leaves_running_apps_and_report_alone(self):
        with mock.patch.object(builder, "preflight", create=True, return_value={"ok": False, "reasons": ["busy"]}):
            rows = self.rebuild()
        self.close.assert_not_called()
        self.process.assert_not_called()
        self.assertTrue(rows and all(r["status"] == "deferred" for r in rows))
        self.assertEqual(json.loads(self.report.read_text(encoding="utf-8")), self.stale)

    def test_unknown_id_cannot_silently_shrink_a_release(self):
        self.patch(builder, "load_registry", return_value=[self.entry])
        with self.assertRaisesRegex(release.ReleaseError, "typo"):
            release.rebuild_outdated(only=["demo", "typo"], dry_run=True, exe_dir=str(self.out))
        self.audit.assert_not_called()
        self.process.assert_not_called()

    def test_requested_missing_exe_cannot_be_omitted_from_candidate(self):
        self.audit_row.update(present=True, registry_aliases=[], outdated=False)
        other = dict(self.audit_row, id="other", exe_name="Other Tool", present=False)
        self.audit.return_value["rows"].append(other)
        with self.assertRaisesRegex(release.ReleaseError, "other"):
            release.make_rc(only=["Demo", "other"], exe_dir=str(self.out),
                            releases_root=str(self.root / "releases"))
        self.assertFalse((self.root / "releases").exists())

    def test_successful_exit_requires_current_evidence(self):
        self.process.return_value = subprocess.CompletedProcess([], 0, "", "")
        with mock.patch.object(builder, "preflight", create=True, return_value={"ok": True, "reasons": []}):
            row = self.rebuild()[0]
            self.assertEqual(row["status"], "failed")
            self.assertNotEqual(row["exit"], 0)
            self.assertEqual(row["child_exit"], 0)

    def test_skipped_unchanged_is_not_a_recovery_failure(self):
        self.report.write_text(json.dumps({"tools": [{"id": "demo", "status": "unchanged",
                                                      "sha256": self.sha}]}), encoding="utf-8")
        self.assertFalse(recovery.inspect_build_report(self.report)["recoverable"])

    def test_open_tool_is_left_running(self):
        self.running.return_value = [123]
        with mock.patch.object(builder, "preflight", return_value={"ok": True}):
            row = self.rebuild()[0]
        self.assertEqual(row["status"], "deferred")
        self.close.assert_not_called()
        self.process.assert_not_called()

    def test_unavailable_process_list_cannot_authorize_replacement(self):
        self.running.return_value = None
        with mock.patch.object(builder, "preflight", return_value={"ok": True}):
            row = self.rebuild()[0]
        self.assertEqual(row["status"], "deferred")
        self.assertIn("process", " ".join(row["why"]).lower())
        self.process.assert_not_called()

    def test_legacy_close_call_cannot_discard_unsaved_work(self):
        self.running.return_value = [123]
        with mock.patch.object(release, "close_running", self.original_close):
            with self.assertRaises(release.ReleaseError):
                release.close_running("Demo")
        self.process.assert_not_called()

    def test_process_snapshot_failure_is_not_an_empty_list(self):
        import bw1_proclist
        self.patch(bw1_proclist, "snapshot", return_value=None)
        self.process.side_effect = OSError("tasklist unavailable")
        self.assertIsNone(self.original_running("Demo.exe"))
        self.process.side_effect = None
        self.process.return_value = subprocess.CompletedProcess([], 1, "", "access denied")
        self.assertIsNone(self.original_running("Demo.exe"))
        self.process.return_value = subprocess.CompletedProcess([], 0, '"Demo.exe","42","Console"', "")
        self.assertEqual(self.original_running("Demo.exe"), [42])

    def test_current_report_must_match_published_bytes(self):
        def fake_child(cmd, **kw):
            self.stale["request_id"] = cmd[cmd.index("--request-id") + 1]
            self.report.write_text(json.dumps(self.stale), encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        self.process.side_effect = fake_child
        with mock.patch.object(builder, "preflight", return_value={"ok": True}):
            self.assertEqual(self.rebuild()[0]["status"], "built")
            self.exe.write_bytes(b"different")
            row = self.rebuild()[0]
            self.assertEqual(row["status"], "failed")
            self.assertIsNone(row["sha256"])


class GuardChecks(Fixture):
    def setUp(self):
        super().setUp()
        self.mode = self.patch(guard.scheduler, "gaming_mode", return_value=False)
        self.running = self.patch(guard.scheduler, "game_processes_running", return_value=False)
        self.patch(guard.queue, "LOCK", new=str(self.root / "build.lock"))
        self.patch(guard.queue, "blocker", return_value=None)
        self.patch(guard.queue, "acts_running", return_value=False)
        self.patch(guard.storage, "LEDGER", new=self.root / "reservations.json")
        self.stack.enter_context(mock.patch.dict(os.environ, {"BW_EXE_BUILDS": "1"}))

    def fake_capacity(self):
        self.patch(guard, "volume_checks", return_value=[
            dict(drive="Z:", roles=["scratch", "output"], target=str(self.out), reserve_gb=6, ok=True)
        ])
        self.patch(__import__("psutil"), "virtual_memory",
                   return_value=types.SimpleNamespace(available=20 * 2**30, percent=50))
        self.patch(__import__("psutil"), "cpu_percent", return_value=10.0)

    def test_game_launcher_unknown_mode_and_monitor_failure_hold(self):
        for mode, running in ((True, False), (False, True), (None, False), (False, None)):
            self.mode.return_value = mode
            self.running.return_value = running
            with self.assertRaises(guard.Deferred):
                guard.require_idle()
        self.running.side_effect = OSError("snapshot failed")
        with self.assertRaises(guard.Deferred):
            guard.require_idle()

    def test_switch_blocks_real_work_but_never_creates_files(self):
        self.fake_capacity()
        os.environ["BW_EXE_BUILDS"] = "0"
        report = guard.preflight(self.out, self.root)
        self.assertFalse(report["ok"])
        self.assertIn("BW_EXE_BUILDS", guard.describe(report))
        self.assertEqual(list(self.root.iterdir()), [self.script])

    def test_readiness_exposes_the_cpu_ram_and_number_waiting_without_moving_tickets(self):
        self.fake_capacity()
        waiting = self.patch(guard.queue, "tickets", return_value=[("first", {}), ("second", {})])
        report = guard.preflight(self.out, self.root)
        self.assertFalse(report["ok"])
        self.assertEqual(report["resources"]["cpu_percent"], 10.0)
        self.assertEqual(report["resources"]["available_ram_gib"], 20.0)
        self.assertEqual(report["resources"]["queue_length"], 2)
        self.assertIn("2 waiting", guard.describe(report))
        waiting.assert_called_once_with(guard.queue.LOCK, move=False)

    def test_missing_watch_dependency_and_short_ram_defer(self):
        self.fake_capacity()
        with mock.patch.dict(sys.modules, {"bw_job_guard": None}):
            self.assertFalse(guard.preflight(self.out, self.root)["ok"])
        with mock.patch("psutil.virtual_memory", return_value=types.SimpleNamespace(available=1024, percent=96)):
            self.assertIn("RAM", guard.describe(guard.preflight(self.out, self.root)))
        with mock.patch("psutil.cpu_percent", return_value=99):
            self.assertIn("CPU", guard.describe(guard.preflight(self.out, self.root)))

    def test_combines_scratch_and_output_once_per_volume(self):
        self.patch(guard.disk, "volume_for", return_value=("Z:", self.root))
        def assess(path, min_free_gb, reserve_gb):
            drive_id = str(path)[:2] if str(path) in ("C:\\", "F:\\") else "Z:"
            return dict(drive=drive_id, reserve_gb=reserve_gb, ok=True)
        self.patch(guard.disk, "check_space", side_effect=assess)
        rows = [r for r in guard.volume_checks(self.out, self.root) if r["drive"] == "Z:"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["roles"], ["scratch", "output"])
        self.assertEqual(rows[0]["reserve_gb"], guard.storage_manager.SPACE_MINIMUMS["build_gb"] + 1)

    def test_disconnected_output_does_not_hide_other_volume_readings(self):
        def resolve(path):
            if path == self.out:
                raise OSError("output offline")
            return "Z:", self.root

        def assess(path, **kw):
            drive_id = "Z:" if str(path) == str(self.root) else str(path)[:2]
            return dict(drive=drive_id, ok=True, **kw)

        self.patch(guard.disk, "volume_for", side_effect=resolve)
        self.patch(guard.disk, "check_space", side_effect=assess)
        report = guard.preflight(self.out, self.root)
        self.assertFalse(report["ok"])
        self.assertIn("output offline", guard.describe(report))
        roles = {r["roles"][0]: r for r in report["volumes"]}
        self.assertTrue(roles["scratch"]["ok"])
        self.assertFalse(roles["output"]["ok"])
        self.assertIsNone(roles["output"].get("available_gb"))
        self.assertFalse(self.out.exists())

    def test_disk_probe_error_and_read_only_busy_queue(self):
        with mock.patch.object(guard.disk, "volume_for", side_effect=OSError("offline")):
            report = guard.preflight(self.out, self.root)
        self.assertFalse(report["ok"])
        self.assertIn("offline", guard.describe(report))
        self.fake_capacity()
        with guard.queue.build_slot("first"):
            self.assertFalse(guard.preflight(self.out, self.root)["ok"])
            with self.assertRaises(guard.Deferred):
                with guard.job(self.out, self.root, "second"):
                    self.fail("a second heavy job ran")
            self.assertTrue(Path(guard.queue.LOCK).is_file())
        self.assertFalse(Path(guard.queue.LOCK).exists())

    def test_lock_and_reservations_are_released_on_failure(self):
        self.fake_capacity()
        with self.assertRaisesRegex(RuntimeError, "fixture failed"):
            with guard.job(self.out, self.root, "fixture"):
                self.assertTrue(Path(guard.queue.LOCK).exists())
                self.assertEqual(guard.storage.reservation_totals(), {"Z": 6 * 2**30})
                raise RuntimeError("fixture failed")
        self.assertFalse(Path(guard.queue.LOCK).exists())
        self.assertEqual(guard.storage.reservation_totals(), {})

    def test_state_rechecked_after_acquiring_the_queue(self):
        self.fake_capacity()
        self.assertTrue(guard.preflight(self.out, self.root)["ok"])
        self.running.return_value = True
        with self.assertRaises(guard.Deferred):
            with guard.job(self.out, self.root, "fixture"):
                self.fail("game opened before job")
        self.assertFalse(Path(guard.queue.LOCK).exists())
        self.assertFalse(guard.storage.LEDGER.exists())

    def test_latest_reservation_cannot_be_ignored(self):
        self.fake_capacity()
        guard.volume_checks.side_effect = [
            [dict(drive="Z:", roles=["scratch"], ok=True)],
            [dict(drive="Z:", roles=["scratch"], ok=False, reason="space promised elsewhere")],
        ]
        with self.assertRaisesRegex(guard.Deferred, "promised elsewhere"):
            with guard.job(self.out, self.root, "fixture"):
                self.fail("overcommitted")
        self.assertFalse(Path(guard.queue.LOCK).exists())
        self.assertFalse(guard.storage.LEDGER.exists())

    def test_short_child_exit_code_and_large_output_do_not_deadlock(self):
        self.fake_capacity()
        with guard.job(self.out, self.root, "light fixture"):
            result = guard.run([sys.executable, "-B", "-c", "print('a'*80000);print('done');raise SystemExit(3)"],
                               cwd=self.root)
        self.assertEqual(result.returncode, 3)
        self.assertLessEqual(len(result.stdout), 16384)
        self.assertTrue(result.stdout.strip().endswith("done"))
        self.assertEqual(guard.storage.reservation_totals(), {})

    def test_only_the_packaging_child_waits_for_a_quiet_interval_then_finishes(self):
        import bw_job_guard
        self.fake_capacity()
        pulse = self.root / "tick"
        # A real lightweight Python process. Only the game signal and poll times are fixtures.
        code = ("import sys,time\nwith open(sys.argv[1],'wb',buffering=0) as f:\n"
                " for n in range(30): f.write(b'x'); time.sleep(.025)\nprint('resumed')")
        started = []
        frozen = []
        messages = []

        def game():
            if not pulse.exists() or pulse.stat().st_size < 4:
                return False
            if not started:
                started.append(time.monotonic())
            elapsed = time.monotonic() - started[0]
            if .12 <= elapsed <= .50:
                frozen.append(pulse.stat().st_size)
            return elapsed < .35

        self.running.side_effect = game
        watch = bw_job_guard.watch
        def quick(pid, **kw):
            self.assertNotEqual(pid, os.getpid())
            return watch(pid, look=.025, quiet=.25, say=lambda msg, **_: messages.append(msg), **kw)
        self.patch(bw_job_guard, "watch", side_effect=quick)
        with guard.job(self.out, self.root, "light fixture"):
            result = guard.run([sys.executable, "-B", "-c", code, str(pulse)], cwd=self.root, timeout=5)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "resumed")
        self.assertGreaterEqual(len(frozen), 2)
        self.assertEqual(len(set(frozen)), 1)
        self.assertLess(frozen[0], pulse.stat().st_size)
        self.assertEqual(len(messages), 2)
        self.assertEqual(guard.storage.reservation_totals(), {})

    def test_timed_out_child_releases_the_build_slot(self):
        self.fake_capacity()
        with self.assertRaises(subprocess.TimeoutExpired):
            with guard.job(self.out, self.root, "timeout fixture"):
                guard.run([sys.executable, "-B", "-c", "import time;time.sleep(4)"], cwd=self.root, timeout=.1)
        self.assertFalse(Path(guard.queue.LOCK).exists())
        self.assertEqual(guard.storage.reservation_totals(), {})

    def test_resource_monitor_samples_drives_once_and_does_not_round_into_a_pass(self):
        probes = self.patch(resources, "gb_free", side_effect=[14.999, 40.0])
        self.patch(resources, "ps", side_effect=["17000\n17000", "1024 512"])
        status = resources.snapshot()
        self.assertEqual(probes.call_count, 2)
        self.assertFalse(status["ok"])
        self.assertEqual(status["pagefile_allocated_mb"], 34000)
        self.assertIn("Pagefile", " ".join(status["warn"]))


class HealthEvidence(Fixture):
    def setUp(self):
        super().setUp()
        self.out.mkdir()
        self.mirror = self.root / "mirror"
        self.mirror.mkdir()
        self.exe = self.out / "Demo.exe"
        self.exe.write_bytes(b"fixture")
        reg = self.root / "tools" / "registry"
        reg.mkdir(parents=True)
        self.registry = reg / "demo.json"
        self.registry.write_text(json.dumps(self.entry), encoding="utf-8")
        self.patch(builder, "load_registry", return_value=[self.entry])

    def row(self, refresh=True):
        report = tracker.scan(self.root, self.out, self.mirror, self.root / "remote", verify_exe_sha256=refresh)
        return report["entries"][0]

    def test_local_size_remains_available_without_a_mirror(self):
        row = drive.audit(self.out, self.mirror)["rows"][0]
        self.assertEqual(row["local_bytes"], self.exe.stat().st_size)
        self.assertIsNone(row["drive_exact_sha256_match"])

    def test_missing_required_helper_never_counts_as_current_in_release_audit(self):
        entry = dict(self.entry, helpers=[str(self.root / "missing.py")])
        row = release.audit_entry(entry, str(self.out), source_fn=lambda *_: [str(self.script)])
        self.assertTrue(row.get("missing_sources"))
        self.assertEqual(row["status"], "OUTDATED")
        self.assertTrue(row["outdated"])

    def test_drive_stat_error_does_not_break_the_local_audit(self):
        real_stat = Path.stat
        def stat(path, *args, **kwargs):
            if path == self.mirror / self.exe.name:
                raise PermissionError("mirror unavailable")
            return real_stat(path, *args, **kwargs)
        with mock.patch.object(Path, "stat", stat):
            evidence = drive.audit(self.out, self.mirror)["rows"][0]
            self.assertEqual(evidence["comparison_error"], "PermissionError")
            self.assertEqual(evidence["local_bytes"], self.exe.stat().st_size)
            self.assertIsNone(self.row()["sha256_verification"]["exe_match"])

    def test_missing_source_invalidates_previous_build_and_smoke(self):
        self.registry.write_text(json.dumps(dict(self.entry, helpers=["gone.py"])), encoding="utf-8")
        report = {"tools": [dict(self.entry, status="built", smoke="ok")]}
        (self.out / "build_report.json").write_text(json.dumps(report), encoding="utf-8")
        row = self.row(False)
        self.assertTrue(row["requires_rebuild"])
        self.assertTrue(row["requires_executable_smoke_test"])
        self.assertEqual(row["source_modification_status"], "missing_source")
        self.assertNotEqual(row["executable_smoke_test"], "ok")

    def test_missing_drive_exe_is_not_a_verified_mismatch(self):
        row = self.row()
        self.assertFalse(row["sha256_verification"]["exe_hashes_verified"])
        self.assertIsNone(row["sha256_verification"]["exe_match"])
        self.assertEqual(row["google_drive_synchronization_status"]["exe"], "missing_or_unverified")

    def test_cached_comparison_does_not_prove_a_now_missing_copy_or_a_new_build(self):
        other = self.mirror / self.exe.name
        other.write_bytes(b"fixture")
        self.assertTrue(self.row()["sha256_verification"]["exe_match"])
        other.rename(self.mirror / "archived.exe")
        self.assertFalse(self.row(False)["sha256_verification"]["exe_hashes_verified"])
        other.write_bytes(b"fixture")
        self.exe.write_bytes(b"changed build")
        self.assertFalse(self.row(False)["sha256_verification"]["exe_hashes_verified"])
        now = self.row()
        self.assertTrue(now["sha256_verification"]["exe_hashes_verified"])
        self.assertFalse(now["sha256_verification"]["exe_match"])

    def test_missing_mount_does_not_turn_a_cached_audit_into_a_refresh(self):
        (self.mirror / self.exe.name).write_bytes(b"fixture")
        self.assertTrue(self.row()["sha256_verification"]["exe_match"])
        self.mirror.rename(self.root / "offline")
        report = tracker.scan(self.root, self.out, self.mirror, self.root / "remote", verify_exe_sha256=True)
        self.assertFalse(report["drive_sha256_audit_refreshed"])
        self.assertIsNone(report["entries"][0]["sha256_verification"]["exe_match"])

    @unittest.skipUnless(os.name == "nt", "Windows Studio desktop controls")
    def test_drive_button_and_saved_report_distinguish_match_mismatch_and_disconnect(self):
        import importlib.machinery
        import tkinter as tk
        loader = importlib.machinery.SourceFileLoader("health_window_test", str(TOOLS / "studio_health.pyw"))
        ui = types.ModuleType(loader.name)
        ui.__file__ = loader.path
        loader.exec_module(ui)
        ui.ROOT = self.root
        ui.build_readiness = lambda: {"ok": True, "reasons": [], "volumes": []}
        real_report = ui.write_upgrade_report
        ui.write_upgrade_report = lambda root, **kwargs: real_report(
            root, local_exe_dir=self.out, drive_exe_dir=self.mirror, drive_source_dir=self.root / "remote", **kwargs)
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        errors = []
        root.report_callback_exception = lambda kind, value, tb: errors.append(str(value))
        app = ui.HealthWindow(root)

        def finish():
            until = time.monotonic() + 20
            while app.busy and not errors and time.monotonic() < until:
                root.update()
                time.sleep(.01)
            self.assertFalse(app.busy)
            self.assertEqual(errors, [])
            self.assertNotIn("error", app.report)

        finish()
        other = self.mirror / self.exe.name
        for content, expected, label in ((b"fixture", True, "1 matching"), (b"other", False, "1 different"),
                                         (None, None, "1 unchecked")):
            if content is None:
                self.mirror.rename(self.root / "offline")
            else:
                other.write_bytes(content)
            app.buttons["upgrade"].invoke()
            self.assertTrue(app.save_button.instate(["disabled"]))
            finish()
            self.assertIn(label, app.view.get("1.0", "end"))
            if expected is False:
                self.assertIn("Different EXEs\ndemo", app.view.get("1.0", "end"))
            if expected is None:
                self.assertIn("No fresh comparison", app.view.get("1.0", "end"))
            self.assertIs(app.report["entries"][0]["sha256_verification"]["exe_match"], expected)
            self.assertEqual(app.report["drive_sha256_audit_refreshed"], content is not None)
            app.toggle.invoke()
            saved = self.root / "saved.json"
            with mock.patch.object(ui.filedialog, "asksaveasfilename", return_value=str(saved)):
                app.save_button.invoke()
            self.assertEqual(json.loads(saved.read_text(encoding="utf-8")), app.report)
            self.assertEqual(json.loads(app.view.get("1.0", "end")), app.report)

    def test_unreadable_cloud_cache_does_not_break_the_rest_of_health(self):
        (self.mirror / self.exe.name).write_bytes(b"fixture")
        self.patch(drive, "_sha256", side_effect=OSError("cache offline"))
        row = self.row()
        self.assertTrue(row["requires_synchronization"])
        self.assertFalse(row["sha256_verification"]["exe_hashes_verified"])

    def test_folder_helpers_are_source_files_not_missing_paths(self):
        helper = self.root / "tools" / "support"
        helper.mkdir()
        (helper / "file.py").write_text("x=1\n", encoding="utf-8")
        self.registry.write_text(json.dumps(dict(self.entry, helpers=["support"])), encoding="utf-8")
        row = self.row(False)
        self.assertEqual(row["missing_source_files"], [])
        self.assertIn("tools/support/file.py", [item["path"] for item in row["source_files"]])
        with mock.patch.object(tracker, "scan", return_value={}):
            self.assertFalse(health.inspect(self.root)["entries"][0]["issues"])


class PackageTransaction(Fixture):
    def setUp(self):
        super().setUp()
        self.out.mkdir()
        self.work = self.root / "work"
        self.work.mkdir()
        self.published = self.out / "Demo.exe"
        self.published.write_bytes(b"old")
        self.patch(builder, "load_registry", return_value=[self.entry])
        self.patch(builder, "lock_busy", return_value=[])
        self.patch(builder, "preflight", return_value={"ok": True, "work": str(self.work)})
        self.patch(builder, "source_files", return_value=[str(self.script)])
        self.patch(builder.sm, "check_space_before_build")
        self.patch(builder.sm, "require_space")
        self.patch(guard, "job", side_effect=lambda *args: contextlib.nullcontext())
        self.idle = self.patch(guard, "require_idle")
        self.child = self.patch(guard, "run", side_effect=self.fake_build)

    def fake_build(self, cmd, **kwargs):
        if "--bw-run" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "BW_EXE_OK\n", "")
        dist = Path(cmd[cmd.index("--distpath") + 1])
        self.assertTrue(dist.is_relative_to(self.work))
        self.assertNotEqual(dist, self.out)
        dist.mkdir()
        (dist / "Demo.exe").write_bytes(b"candidate")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def build(self, *args):
        code = builder.main(["--out", str(self.out), *args])
        report = json.loads((self.out / "build_report.json").read_text(encoding="utf-8"))
        self.assertEqual(list(self.work.iterdir()), [])
        return code, report["tools"][0]

    def test_edit_with_same_size_and_timestamp_during_smoke_cannot_be_published(self):
        def change(cmd, **kw):
            if "--bw-run" in cmd:
                stat = self.script.stat()
                self.script.write_text("None\n", encoding="utf-8")
                os.utime(self.script, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                self.assertEqual(self.script.stat().st_size, stat.st_size)
            return self.fake_build(cmd, **kw)
        self.child.side_effect = change
        code, row = self.build()
        self.assertEqual(code, 1)
        self.assertIn("changed during packaging", row["why"])
        self.assertEqual(self.published.read_bytes(), b"old")

    def test_late_hold_preserves_previous_executable(self):
        self.idle.side_effect = [None, guard.Deferred("Gaming Mode")]
        code, row = self.build()
        self.assertEqual(code, 75)
        self.assertEqual(row["status"], "deferred")
        self.assertEqual(self.published.read_bytes(), b"old")

    def test_supplemental_build_gets_the_same_verified_backup_and_smoke(self):
        self.patch(extra, "DIST", new=str(self.out))
        self.patch(extra, "EXTRA", new=[("Demo", str(self.script))])
        self.patch(extra, "preflight", new=builder.preflight)
        self.assertEqual(extra.main(["--only", "demo.py"]), 0)
        row = json.loads((self.out / "extra_build_report.json").read_text(encoding="utf-8"))["tools"][0]
        self.assertEqual(Path(row["backup"]).read_bytes(), b"old")
        self.assertEqual(row["smoke"], "ok")
        self.assertEqual(row["sha256"], hashlib.sha256(b"candidate").hexdigest())
        self.assertEqual(self.published.read_bytes(), b"candidate")
        self.assertFalse((self.out / "build_report.json").exists())

    def test_matching_inputs_and_exe_skip_further_packaging(self):
        code, first = self.build()
        self.assertEqual((code, first["status"]), (0, "built"))
        self.child.reset_mock()
        code, row = self.build("--skip-unchanged")
        self.assertEqual((code, row["status"]), (0, "unchanged"))
        self.assertEqual(row["sha256"], first["sha256"])
        self.child.assert_not_called()
        self.assertFalse(recovery.inspect_build_report(self.out / "build_report.json")["recoverable"])


if __name__ == "__main__":
    unittest.main()
