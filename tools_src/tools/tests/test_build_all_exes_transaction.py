import contextlib
import json
import os
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

import tools.build_all_exes as B
from tools.build_all_exes import promote_exe, worker_env


class PromoteExeTransactionTests(unittest.TestCase):
    def test_failed_smoke_does_not_replace_existing_exe(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            candidate, published = root / "candidate.exe", root / "tool.exe"
            candidate.write_bytes(b"new-but-broken")
            published.write_bytes(b"known-good")
            result = promote_exe(candidate, published, run_smoke=True,
                                 smoke_fn=lambda _p: (False, "intentional fixture failure"))
            self.assertFalse(result["ok"])
            self.assertTrue(result["previous_exe_preserved"])
            self.assertEqual(published.read_bytes(), b"known-good")

    def test_success_backs_up_and_atomically_promotes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            candidate, published = root / "candidate.exe", root / "tool.exe"
            candidate.write_bytes(b"new-good")
            published.write_bytes(b"old-good")
            result = promote_exe(candidate, published, run_smoke=True,
                                 smoke_fn=lambda _p: (True, "ok"))
            self.assertTrue(result["ok"])
            self.assertEqual(published.read_bytes(), b"new-good")
            self.assertTrue(result["backup"])
            self.assertEqual(Path(result["backup"]).read_bytes(), b"old-good")
            self.assertEqual(len(result["sha256"]), 64)

    def test_worker_env_isolates_pyinstaller_config_dir_when_parallel(self):
        with tempfile.TemporaryDirectory() as td:
            env_seq = worker_env(td, parallel=False, base_env={"PATH": "x"})
            self.assertNotIn("PYINSTALLER_CONFIG_DIR", env_seq)
            env_par = worker_env(td, parallel=True, base_env={"PATH": "x"})
            cfg = env_par.get("PYINSTALLER_CONFIG_DIR")
            self.assertTrue(cfg and Path(cfg).is_dir())
            self.assertTrue(Path(cfg).resolve().is_relative_to(Path(td).resolve()))

    def test_parallel_jobs_worker_exception_does_not_abort_batch_or_report(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out_dir = root / "out"
            work_base = root / "work"
            work_base.mkdir()
            entries = []
            for idx in (1, 2, 3):
                script = root / f"tool_{idx}.py"
                script.write_text("print('ok')\n", encoding="utf-8")
                entries.append({
                    "id": f"tool_{idx}",
                    "exe_name": f"Tool {idx}",
                    "script": str(script),
                })

            seen_cfg_dirs = []
            lock = threading.Lock()

            def fake_run(cmd, cwd=None, capture_output=True, text=True, env=None):
                cfg = (env or {}).get("PYINSTALLER_CONFIG_DIR")
                with lock:
                    seen_cfg_dirs.append(cfg)
                dist = cmd[cmd.index("--distpath") + 1]
                name = cmd[cmd.index("--name") + 1]
                if name == "Tool 2":
                    raise PermissionError("simulated pyinstaller cache lock")
                Path(dist).mkdir(parents=True, exist_ok=True)
                (Path(dist) / f"{name}.exe").write_bytes(f"exe-{name}".encode("ascii"))
                return types.SimpleNamespace(returncode=0, stdout="", stderr="")

            fake_sm = types.SimpleNamespace(
                builds_dir=lambda: str(work_base),
                check_space_before_build=lambda *_a, **_k: None,
                require_space=lambda *_a, **_k: None,
                StorageError=RuntimeError,
            )

            with (
                mock.patch.object(B, "load_registry", return_value=entries),
                mock.patch.object(B, "has_module", return_value=True),
                mock.patch.object(B, "lock_busy", return_value=[]),
                mock.patch.object(B, "sm", fake_sm),
                mock.patch.object(B, "preflight", return_value={"ok": True, "work": str(work_base)}),
                mock.patch.object(B.guard, "job", side_effect=lambda *args: contextlib.nullcontext()),
                mock.patch.object(B.guard, "require_idle"),
                mock.patch.object(B.guard, "run", side_effect=fake_run),
            ):
                rc = B.main(["--out", str(out_dir), "--jobs", "3", "--no-smoke"])

            self.assertEqual(rc, 1)
            self.assertEqual(len(seen_cfg_dirs), 3)
            self.assertTrue(all(seen_cfg_dirs))
            self.assertEqual(len(set(seen_cfg_dirs)), 3, "each parallel worker must get its own PYINSTALLER_CONFIG_DIR")
            report_path = out_dir / "build_report.json"
            self.assertTrue(report_path.is_file(), "build_report.json must still be written after a worker exception")
            report = json.loads(report_path.read_text(encoding="utf-8"))
            by_id = {row["id"]: row for row in report["tools"]}
            self.assertEqual(by_id["tool_1"]["status"], "built")
            self.assertEqual(by_id["tool_2"]["status"], "failed")
            self.assertIn("PermissionError", by_id["tool_2"]["why"])
            self.assertEqual(by_id["tool_3"]["status"], "built")
            self.assertEqual(list(work_base.iterdir()), [], "all worker temp directories must be cleaned up")


if __name__ == "__main__":
    unittest.main()
