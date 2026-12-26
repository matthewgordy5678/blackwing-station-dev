"""Offline unit tests for staged bw_universal_packer v1041 cmd_build retry/fail-closed/resume fixes.

Mocks custom_ff_core linker execution and register_all: ZERO real linker calls, ZERO game writes.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

STAGED_PACKER = Path(__file__).resolve().parent / "bw_universal_packer.py"
REPO_TOOLS = Path(__file__).resolve().parents[4] / "tools"
if str(REPO_TOOLS) not in sys.path:
    sys.path.insert(0, str(REPO_TOOLS))
if str(REPO_TOOLS / "re") not in sys.path:
    sys.path.insert(0, str(REPO_TOOLS / "re"))


def _load_staged_packer():
    spec = importlib.util.spec_from_file_location("bw_universal_packer_staged_v1041", STAGED_PACKER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


P = _load_staged_packer()


def _make_stage(root: Path, model_names: list[str]) -> Path:
    stage_dir = root / "pack_01"
    (stage_dir / "casts").mkdir(parents=True)
    (stage_dir / "mat").mkdir(parents=True)
    for n in model_names:
        (stage_dir / "casts" / f"{n}.cast").write_bytes(b"cast")
    (stage_dir / "mat" / "kino.materials.json").write_text("{}", encoding="utf-8")
    stage = {
        "map": "kino",
        "models": [{"name": n, "material": "mat_a", "material_bound": True} for n in model_names],
    }
    (stage_dir / "stage.json").write_text(json.dumps(stage), encoding="utf-8")
    return stage_dir


def _make_args(stage_dir: Path, **kw):
    defaults = dict(
        map="kino",
        stage=str(stage_dir),
        name="kmod_test_p01",
        resume=False,
        model_retries=1,
        allow_partial=False,
        retry_delay=0.0,
        lock_delay=0.0,
    )
    defaults.update(kw)
    return argparse.Namespace(**defaults)


class PackerBuildGateTests(unittest.TestCase):
    def _fake_linker_factory(self, fail_plan: dict[str, list[str | None]]):
        """Returns (run_linker_fn, call_counts) where fail_plan maps model name -> list of error strings
        (or None for empty return) to trigger on consecutive attempts before succeeding."""
        counts: dict[str, int] = {}

        def fake_run_linker(linker, step, argv, build_dir):
            build_dir = Path(build_dir)
            step_dir = build_dir / step
            proj_dir = step_dir / "project"
            proj_dir.mkdir(parents=True, exist_ok=True)
            proj_file = proj_dir / "project.bo7.json"
            if step == "new-project":
                proj_file.write_text("{}", encoding="utf-8")
                return str(proj_file)
            if step == "compile-bo7-material":
                (step_dir / "native-material-report.json").write_text(
                    json.dumps({"materials": [{"name": "mat_a", "hash": "0x1234"}]}),
                    encoding="utf-8",
                )
                proj_file.write_text("{}", encoding="utf-8")
                return str(proj_file)
            if argv[0] == "compile-bo7-model":
                mname = argv[argv.index("--name") + 1]
                idx = counts.get(mname, 0)
                counts[mname] = idx + 1
                plan = fail_plan.get(mname, [])
                if idx < len(plan):
                    err = plan[idx]
                    if err is None:
                        return None
                    raise RuntimeError(err)
                (step_dir / "native-model-report.json").write_text("{}", encoding="utf-8")
                proj_file.write_text(json.dumps({"last": mname}), encoding="utf-8")
                return str(proj_file)
            raise AssertionError(f"unexpected step {step}")

        return fake_run_linker, counts

    def test_transient_non_lock_failure_recovers_on_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage_dir = _make_stage(Path(tmp), ["m0", "m1", "m2"])
            fake_run, counts = self._fake_linker_factory({"m1": ["compile-bo7-model exit 1"]})
            registered = []

            def fake_reg(made, prev, reg_dir):
                registered.extend(made)
                ff = Path(reg_dir) / "fastfiles" / "kmod_test_p01.ff"
                ff.parent.mkdir(parents=True, exist_ok=True)
                ff.write_bytes(b"IWffa100")
                return prev

            with mock.patch.object(P.C, "audit_linker_bundle", return_value={"execution_authorized": True}), \
                 mock.patch.object(P.C, "run_linker", side_effect=fake_run), \
                 mock.patch.object(P, "register_all", side_effect=fake_reg), \
                 mock.patch("shutil.disk_usage", return_value=mock.Mock(free=100 * 1024**3)):
                rc = P.cmd_build(_make_args(stage_dir))

            self.assertEqual(rc, 0)
            self.assertEqual(counts["m1"], 2)
            self.assertEqual(registered, ["m0", "m1", "m2"])
            prog = json.loads((stage_dir / "build" / "progress.json").read_text(encoding="utf-8"))
            self.assertEqual(prog["compiled"], 3)
            self.assertEqual(prog["failed"], [])

    def test_persistent_failure_fails_closed_and_skips_register(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage_dir = _make_stage(Path(tmp), ["m0", "m1", "m2"])
            fake_run, counts = self._fake_linker_factory(
                {"m1": ["compile exit 1", "compile exit 1 again"]}
            )
            reg_mock = mock.Mock()

            with mock.patch.object(P.C, "audit_linker_bundle", return_value={"execution_authorized": True}), \
                 mock.patch.object(P.C, "run_linker", side_effect=fake_run), \
                 mock.patch.object(P, "register_all", reg_mock), \
                 mock.patch("shutil.disk_usage", return_value=mock.Mock(free=100 * 1024**3)):
                rc = P.cmd_build(_make_args(stage_dir, model_retries=1))

            self.assertEqual(rc, 2)
            self.assertEqual(counts["m1"], 2)
            reg_mock.assert_not_called()
            prog = json.loads((stage_dir / "build" / "progress.json").read_text(encoding="utf-8"))
            self.assertEqual(prog["compiled"], 2)
            self.assertEqual(prog["total"], 3)
            self.assertEqual(len(prog["failed"]), 1)
            self.assertEqual(prog["failed"][0]["name"], "m1")

    def test_lock_busy_does_not_consume_model_retry_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage_dir = _make_stage(Path(tmp), ["m0"])
            fake_run, counts = self._fake_linker_factory(
                {"m0": ["lock busy", "lock busy", "transient exit 1"]}
            )
            registered = []

            def fake_reg(made, prev, reg_dir):
                registered.extend(made)
                return prev

            with mock.patch.object(P.C, "audit_linker_bundle", return_value={"execution_authorized": True}), \
                 mock.patch.object(P.C, "run_linker", side_effect=fake_run), \
                 mock.patch.object(P, "register_all", side_effect=fake_reg), \
                 mock.patch("shutil.disk_usage", return_value=mock.Mock(free=100 * 1024**3)):
                rc = P.cmd_build(_make_args(stage_dir, model_retries=1))

            self.assertEqual(rc, 0)
            self.assertEqual(counts["m0"], 4)
            self.assertEqual(registered, ["m0"])

    def test_resume_honors_x00000_steps_only_when_checkpoint_project_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage_dir = _make_stage(Path(tmp), ["m0", "m1"])
            build = stage_dir / "build"
            # Pre-populate x00000 report AND valid checkpoint project
            x0 = build / "x00000"
            (x0 / "project").mkdir(parents=True)
            (x0 / "native-model-report.json").write_text("{}", encoding="utf-8")
            ckpt_proj = x0 / "project" / "project.bo7.json"
            ckpt_proj.write_text("{}", encoding="utf-8")
            (build / "progress.json").write_text(
                json.dumps({"project": str(ckpt_proj), "compiled": 1, "total": 2}),
                encoding="utf-8",
            )

            fake_run, counts = self._fake_linker_factory({})
            registered = []

            def fake_reg(made, prev, reg_dir):
                registered.extend(made)
                return prev

            with mock.patch.object(P.C, "audit_linker_bundle", return_value={"execution_authorized": True}), \
                 mock.patch.object(P.C, "run_linker", side_effect=fake_run), \
                 mock.patch.object(P, "register_all", side_effect=fake_reg), \
                 mock.patch("shutil.disk_usage", return_value=mock.Mock(free=100 * 1024**3)):
                rc = P.cmd_build(_make_args(stage_dir, resume=True))

            self.assertEqual(rc, 0)
            self.assertNotIn("m0", counts)
            self.assertEqual(counts["m1"], 1)
            self.assertEqual(registered, ["m0", "m1"])

    def test_resume_does_not_skip_without_progress_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage_dir = _make_stage(Path(tmp), ["m0", "m1"])
            build = stage_dir / "build"
            # Stale report on disk, but NO progress.json -> must recompile m0 so prev has m0!
            (build / "x00000").mkdir(parents=True)
            (build / "x00000" / "native-model-report.json").write_text("{}", encoding="utf-8")

            fake_run, counts = self._fake_linker_factory({})
            registered = []

            def fake_reg(made, prev, reg_dir):
                registered.extend(made)
                return prev

            with mock.patch.object(P.C, "audit_linker_bundle", return_value={"execution_authorized": True}), \
                 mock.patch.object(P.C, "run_linker", side_effect=fake_run), \
                 mock.patch.object(P, "register_all", side_effect=fake_reg), \
                 mock.patch("shutil.disk_usage", return_value=mock.Mock(free=100 * 1024**3)):
                rc = P.cmd_build(_make_args(stage_dir, resume=True))

            self.assertEqual(rc, 0)
            self.assertEqual(counts["m0"], 1)
            self.assertEqual(counts["m1"], 1)
            self.assertEqual(registered, ["m0", "m1"])

    def test_allow_partial_registers_surviving_models(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage_dir = _make_stage(Path(tmp), ["m0", "m1"])
            fake_run, _ = self._fake_linker_factory({"m1": [None, None]})
            registered = []

            def fake_reg(made, prev, reg_dir):
                registered.extend(made)
                return prev

            with mock.patch.object(P.C, "audit_linker_bundle", return_value={"execution_authorized": True}), \
                 mock.patch.object(P.C, "run_linker", side_effect=fake_run), \
                 mock.patch.object(P, "register_all", side_effect=fake_reg), \
                 mock.patch("shutil.disk_usage", return_value=mock.Mock(free=100 * 1024**3)):
                rc = P.cmd_build(_make_args(stage_dir, allow_partial=True))

            self.assertEqual(rc, 0)
            self.assertEqual(registered, ["m0"])

    def test_texture_subs_opt_in_only_and_explicitly_labeled_substitute(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            man = root / "m.materials.json"
            man.write_text("{}", encoding="utf-8")
            subs = root / "_subs"
            subs.mkdir()
            sub_png = subs / "i_missing_c.png"
            Image.new("RGB", (64, 64), (180, 40, 40)).save(sub_png)
            row = {"albedo": {"path": "../images/i_missing_c.png"}}

            # Without subs_dirs: remains declared-missing (strict original fidelity default)
            b_default = P.material_binding(row, str(man), [str(root)], "m_test")
            self.assertIn("missing", b_default["albedo"])
            self.assertNotIn("path", b_default["albedo"])

            # With subs_dirs: binds cleanly and labels binding="substitute"
            b_sub = P.material_binding(row, str(man), [str(root)], "m_test", subs_dirs=[str(subs)])
            self.assertEqual(b_sub["albedo"]["binding"], "substitute")
            self.assertEqual(Path(b_sub["albedo"]["path"]), sub_png)

            # write_material_doc counts substituted albedos explicitly
            rows, stats = P.write_material_doc({"m_test": [None]}, {"m_test": b_sub}, {"m_test": row},
                                               None, str(root / "out_img"), 512)
            self.assertEqual(len(rows), 1)
            self.assertEqual(stats["albedo_substituted"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
