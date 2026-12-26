"""Synthetic install + local Python CLI. No game, game assets or extractor required."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bw_launcher_cli as cli


class TestCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.install = self.base / "game & demo {test}"
        self.install.mkdir()
        self.marker = self.install / "demo.exe"
        self.marker.write_bytes(b"fixture")
        self.exports = self.base / "my exports"
        self.logs = []
        self.consume = Mock(return_value="registered")
        self.args = ["-I", "-B", "-c", 'import sys; from pathlib import Path; '
                     'print(sys.argv[1],flush=True); print("progress",file=sys.stderr); '
                     'Path(sys.argv[2],"mesh.obj").write_text("fixture")',
                     "{install_dir}", "{temp_out_dir}"]
        self.config = dict(tool_path=sys.executable, args_template=self.args)

    def preview(self):
        return cli.preview("bo3", self.config, self.install, self.exports, self.marker.is_file)

    def execute(self, plan):
        return cli.run(plan, self.marker.is_file, self.logs.append, self.consume)

    def test_preview_and_run(self):
        plan = self.preview()
        self.assertFalse(self.exports.exists())
        self.assertIn(str(plan.output), plan.command)
        self.assertIn(str(self.install), plan.command)
        sibling = plan.output.parent / "unrelated"
        sibling.parent.mkdir(parents=True)
        sibling.write_text("keep")
        self.consume.side_effect = lambda folder: (folder/"mesh.obj").read_text()
        self.assertEqual(self.execute(plan), "fixture")
        self.assertIn("progress", self.logs)
        self.assertIn(str(self.install), self.logs)
        self.assertFalse(plan.output.exists())
        self.assertEqual(sibling.read_text(), "keep")
        self.assertEqual(list(self.install.iterdir()), [self.marker])
        self.assertEqual(self.marker.read_bytes(), b"fixture")

    def test_missing_tool(self):
        for required in (False, True):
            self.config.update(required=required, tool_path=str(self.base/"unknown.exe"))
            with self.assertRaisesRegex(cli.MissingTool, "exported folder"):
                self.preview()
        self.assertFalse(self.exports.exists())

    def test_unmounted(self):
        plan = self.preview()
        self.marker.rename(self.base/"unmounted")
        with self.assertRaises(cli.ExtractionError):
            self.execute(plan)
        with self.assertRaises(cli.ExtractionError):
            self.preview()
        self.assertFalse(self.exports.exists())

    def test_removed_during_run(self):
        plan = self.preview()
        with self.assertRaisesRegex(cli.ExtractionError, "removed"):
            cli.run(plan, Mock(side_effect=["MOUNTED", "NOT FOUND"]), self.logs.append, self.consume)
        self.consume.assert_not_called()
        self.assertTrue(plan.output.exists())

    def test_failed_or_empty(self):
        for command in ("raise SystemExit(9)", "pass"):
            self.args[3] = command
            plan = self.preview()
            with self.assertRaises(cli.ExtractionError):
                self.execute(plan)
            self.assertTrue(plan.output.is_dir())
        self.consume.assert_not_called()

    def test_keep_failed_import(self):
        plan = self.preview()
        self.consume.return_value = False
        with self.assertRaises(cli.ExtractionError):
            self.execute(plan)
        self.assertTrue((plan.output/"mesh.obj").is_file())

    def test_refuse_bad_arguments(self):
        for args in ("one string", ["{install_dir}"], [*self.args, "{bad}"]):
            self.config["args_template"] = args
            with self.assertRaises(cli.ExtractionError):
                self.preview()
        self.assertFalse(self.exports.exists())

    def test_unsafe_destinations(self):
        with self.assertRaises(cli.ExtractionError):
            cli.preview("../bad", self.config, self.install, self.exports, self.marker.is_file)
        plan = self.preview()
        plan.output.mkdir(parents=True)
        with self.assertRaises(cli.ExtractionError):
            self.execute(plan)
        self.exports = self.install / "exports"
        with self.assertRaises(cli.ExtractionError):
            self.preview()
        self.assertFalse(self.exports.exists())

    def queue(self):
        return [cli.preview(k, self.config, self.install, self.exports, self.marker.is_file)
                for k in ("bo3", "ghosts", "ttcc")]

    def test_batch_rechecks_and_continues(self):
        plans = self.queue()
        events = []
        def consume(key, folder):
            self.assertTrue((folder/"mesh.obj").exists())
            if key == "ghosts":
                raise ValueError("invalid geometry")
        result = cli.batch(plans, lambda key: key != "bo3", self.logs.append, consume,
                           lambda *args: events.append(args), lambda: False)
        self.assertEqual(list(result.values()), ["FAILED", "FAILED", "DONE"])
        self.assertFalse(plans[0].output.exists())
        self.assertTrue(plans[1].output.is_dir())
        self.assertFalse(plans[2].output.exists())
        self.assertEqual(events[-1], ("ttcc", "DONE", 3, 3))
        self.assertEqual([e[0] for e in events if e[1] == "RUNNING"], list(result))

    def test_cancel_after_current(self):
        plans = self.queue()
        result = cli.batch(plans, lambda key: True, self.logs.append, self.consume,
                           Mock(), lambda: self.consume.called)
        self.assertEqual(list(result.values()), ["DONE", "SKIPPED", "SKIPPED"])
        self.consume.assert_called_once_with("bo3", plans[0].output)
        self.assertFalse(any(p.output.exists() for p in plans))

    def test_reject_hardlinks(self):
        self.args[3] = ('import os,sys; from pathlib import Path; '
                        'os.link(Path(sys.argv[1],"demo.exe"), Path(sys.argv[2],"mesh.obj"))')
        with self.assertRaisesRegex(cli.ExtractionError, "Linked file"):
            self.execute(self.preview())
        self.consume.assert_not_called()


if __name__ == "__main__":
    unittest.main()
