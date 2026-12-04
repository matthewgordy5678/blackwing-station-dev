import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import maintenance_recovery as mr


class MaintenanceRecoveryTests(unittest.TestCase):
    def test_checkpoint_is_persistent_and_bounded(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            first = mr.write_checkpoint(root, "asset build", "passed", evidence={"count": 1})
            second = mr.write_checkpoint(root, "runtime gate", "blocked", next_steps=["find interface"])
            saved = json.loads(Path(first["path"]).read_text(encoding="utf-8"))
            self.assertEqual(second["event_count"], 2)
            self.assertEqual(saved["current_task"], "runtime gate")
            self.assertEqual(saved["events"][0]["evidence"]["count"], 1)

    def test_experiment_log_replaces_same_id_instead_of_duplicating(self):
        with tempfile.TemporaryDirectory() as td:
            a = mr.record_experiment(td, "NATIVE-01", "unsupported folder route", "failed", reason="no reader")
            b = mr.record_experiment(td, "NATIVE-01", "unsupported folder route", "failed", reason="confirmed")
            saved = json.loads(Path(a["path"]).read_text(encoding="utf-8"))
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0]["reason"], "confirmed")
            self.assertEqual(saved[0]["failure_reason"], "confirmed")
            self.assertEqual(b["record"]["id"], "NATIVE-01")

    def test_experiment_record_has_complete_schema_and_unknown_defaults(self):
        required = {
            "hypothesis", "category", "required_capability", "prior_experiments",
            "implementation_requirements", "expected_result", "actual_result",
            "failure_reason", "runtime_verification", "affected_tools", "next_action",
        }
        with tempfile.TemporaryDirectory() as td:
            result = mr.record_experiment(td, "NATIVE-02", "zone output probe", "blocked")
            record = result["record"]
            self.assertEqual(record["record_schema"], mr.EXPERIMENT_RECORD_SCHEMA)
            self.assertTrue(required.issubset(record))
            for key in required:
                self.assertEqual(record[key], "unknown", key)

    def test_experiment_record_accepts_full_ledger_fields_and_legacy_update_preserves_them(self):
        with tempfile.TemporaryDirectory() as td:
            first = mr.record_experiment(
                td, "NATIVE-03", "supported interface search", "partial",
                hypothesis="Zone linker can emit a BO7 zone",
                category="zone_compiler",
                required_capability="documented BO7 zone writer",
                prior_experiments=["NATIVE-01", "NATIVE-02"],
                implementation_requirements=["zone format spec", "runtime loader contract"],
                expected_result="a package accepted by a documented backend",
                actual_result="no BO7 writer found in reviewed public tools",
                failure_reason="unavailable public target support",
                runtime_verification="not_run",
                affected_tools=["World Compiler", "Runtime Loader"],
                next_action="keep original map mode gated",
            )
            # Old positional callers must not erase detail fields when updating an ID.
            mr.record_experiment(td, "NATIVE-03", "supported interface search", "blocked")
            saved = json.loads(Path(first["path"]).read_text(encoding="utf-8"))
            self.assertEqual(len(saved), 1)
            record = saved[0]
            self.assertEqual(record["hypothesis"], "Zone linker can emit a BO7 zone")
            self.assertEqual(record["prior_experiments"], ["NATIVE-01", "NATIVE-02"])
            self.assertEqual(record["runtime_verification"], "not_run")
            self.assertEqual(record["next_action"], "keep original map mode gated")

    def test_legacy_experiment_rows_are_preserved_and_unknowns_added(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "data" / "research" / "native_runtime_experiment_log.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps([
                {"id": "OLD-01", "approach": "legacy route", "status": "failed",
                 "evidence": {"source": "readme"}, "reason": "no writer", "next_step": "check other route",
                 "extension_field": "keep me"}
            ]), encoding="utf-8")
            mr.record_experiment(td, "NEW-01", "new route", "partial")
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(len(saved), 2)
            old = saved[0]
            self.assertEqual(old["extension_field"], "keep me")
            self.assertEqual(old["evidence"], {"source": "readme"})
            self.assertEqual(old["failure_reason"], "no writer")
            self.assertEqual(old["next_action"], "check other route")
            self.assertEqual(old["hypothesis"], "unknown")
            self.assertEqual(old["required_capability"], "unknown")
            self.assertEqual(old["affected_tools"], "unknown")

    def test_detects_hash_changes_and_cooperative_owner(self):
        import edit_lock
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "file.py"
            target.write_text("before", encoding="utf-8")
            before = mr.fingerprint_files([target])
            target.write_text("after", encoding="utf-8")
            after = mr.fingerprint_files([target])
            self.assertEqual(mr.compare_fingerprints(before, after)["changed_files"], [str(target.resolve())])
            lock_dir = root / "locks"
            self.assertTrue(edit_lock.acquire(target, "Codex", ttl=60, lock_dir=str(lock_dir)))
            report = mr.concurrent_edit_report(root, lock_dir=str(lock_dir))
            self.assertEqual(report["possible_conflicts"][0]["owner"], "Codex")
            self.assertTrue(edit_lock.release(target, "Codex", lock_dir=str(lock_dir)))

    def test_build_report_identifies_failed_tools_for_recovery(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "build_report.json"
            path.write_text(json.dumps({"started": "x", "tools": [
                {"id": "ok", "status": "built", "smoke": "ok"},
                {"id": "bad", "status": "failed", "smoke": "failed"}]}), encoding="utf-8")
            result = mr.inspect_build_report(path)
            self.assertTrue(result["recoverable"])
            self.assertEqual([x["id"] for x in result["incomplete"]], ["bad"])

    def test_failed_validation_rolls_back_and_preserves_undo(self):
        import bw_backup
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "project"
            backups = Path(td) / "backups"
            root.mkdir()
            source = root / "tool.py"
            source.write_text("known good", encoding="utf-8")
            bid = bw_backup.backup(str(source), "pre-change", backup_root=str(backups))
            source.write_text("regression", encoding="utf-8")
            result = mr.rollback_after_failed_validation(root, bid, {"status": "failed", "returncode": 1},
                                                        backup_root=backups)
            self.assertTrue(result["rolled_back"])
            self.assertEqual(source.read_text(encoding="utf-8"), "known good")
            self.assertTrue(result["restore"]["undo_id"])
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.assertFalse(mr.rollback_after_failed_validation(root, "missing", {"status": "failed"})["rolled_back"])

    def test_relevant_tests_fall_back_to_stdlib_unittest(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            tests = base / "tools" / "tests"
            tests.mkdir(parents=True)
            (tests / "test_sample.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n def test_ok(self): self.assertTrue(True)\n",
                encoding="utf-8")
            with patch.object(mr.importlib.util, "find_spec", return_value=None):
                result = mr.run_relevant_tests(base, changed_files=["tools/unknown.py"])
            self.assertEqual(result["status"], "passed", result)
            self.assertEqual(result["runner"], "unittest")


if __name__ == "__main__":
    unittest.main()
