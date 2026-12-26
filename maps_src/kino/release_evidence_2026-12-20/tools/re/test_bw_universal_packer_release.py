"""Release-polish tests for the staged kino v1041 packer (ai_game_dev_1, 2026-12-20).

Offline only: no linker, no game, temp folders only.
Covers the three polish changes on top of v1041 + retry/fail-closed/resume:
  * texture-subs exclude (an identity-changing substitute must not be applied)
  * split --zone-prefix (bw_models.json names the zone that is actually built)
  * resume_checkpoint (progress.json compiled count must equal the step reports on disk)
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_TOOLS = Path(__file__).resolve().parents[4] / "tools"
for p in (REPO_TOOLS, REPO_TOOLS / "re"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

spec = importlib.util.spec_from_file_location("bw_universal_packer_release", HERE / "bw_universal_packer.py")
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)


class TextureSubsExclude(unittest.TestCase):
    def test_excluded_material_takes_no_substitute_and_stays_missing(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            img = td / "images"
            img.mkdir()
            (img / "normal_n.png").write_bytes(b"n")
            subs = td / "subs"
            subs.mkdir()
            (subs / "missing_c.png").write_bytes(b"s")
            man = td / "materials.json"
            man.write_text("{}", encoding="utf-8")
            row = {"albedo": {"path": "../images/missing_c.png"}, "normal": {"path": "../images/normal_n.png"}}
            ok = P.material_binding(row, str(man), [str(img)], "m_wood", subs_dirs=[str(subs)])
            bad = P.material_binding(row, str(man), [str(img)], "m_gold_trim", subs_dirs=[str(subs)],
                                     subs_exclude={"m_gold_trim"})
            self.assertEqual(ok["albedo"]["binding"], "substitute")
            self.assertEqual(ok["albedo"]["path"], str(subs / "missing_c.png"))
            self.assertNotIn("path", bad["albedo"])
            self.assertEqual(bad["albedo"]["binding"], "manifest")
            self.assertTrue(bad["albedo"]["missing"].endswith("missing_c.png"))
            self.assertEqual(bad["normal"], ok["normal"])
            # without the exclude set the same name is substituted (the exclusion is what stops it)
            again = P.material_binding(row, str(man), [str(img)], "m_gold_trim", subs_dirs=[str(subs)],
                                       subs_exclude={"something_else"})
            self.assertEqual(again["albedo"]["binding"], "substitute")


class SplitZoneNames(unittest.TestCase):
    def test_zone_prefix_names_the_built_zone(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src = td / "stage"
            (src / "casts").mkdir(parents=True)
            names = ["m_a", "m_b", "m_c"]
            for n in names:
                (src / "casts" / (n + ".cast")).write_bytes(b"cast")
            stage = {"map": "kino", "glb": "zm_theater.glb",
                     "models": [{"name": n, "material": "x", "material_bound": True, "tris": 1, "verts": 3} for n in names]}
            (src / "stage.json").write_text(json.dumps(stage), encoding="utf-8")
            (src / "placements.json").write_text(json.dumps({"anchor": [0, 0, 0], "placements": []}), encoding="utf-8")
            out = td / "split"
            args = argparse.Namespace(stage=str(src), out=str(out), pack_size=2,
                                      zone_prefix="kmod_bw_kino_v1041_p")
            self.assertEqual(P.cmd_split(args), 0)
            p1 = json.loads((out / "pack_01" / "bw_models.json").read_text(encoding="utf-8"))
            p2 = json.loads((out / "pack_02" / "bw_models.json").read_text(encoding="utf-8"))
            self.assertEqual(p1["zone"], "kmod_bw_kino_v1041_p01")
            self.assertEqual(p1["mod_folder"], "bw_kino_v1041_p01")
            self.assertEqual(p2["zone"], "kmod_bw_kino_v1041_p02")
            self.assertEqual(p2["mod_folder"], "bw_kino_v1041_p02")
            self.assertEqual([m["name"] for m in p2["models"]], ["m_c"])

    def test_without_prefix_the_old_names_are_kept(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src = td / "stage"
            (src / "casts").mkdir(parents=True)
            stage = {"map": "kino", "glb": "zm_theater.glb",
                     "models": [{"name": "m_a", "material": "x", "material_bound": True, "tris": 1, "verts": 3}]}
            (src / "stage.json").write_text(json.dumps(stage), encoding="utf-8")
            (src / "placements.json").write_text(json.dumps({"anchor": [0, 0, 0], "placements": []}), encoding="utf-8")
            out = td / "split"
            P.cmd_split(argparse.Namespace(stage=str(src), out=str(out), pack_size=2, zone_prefix=""))
            p1 = json.loads((out / "pack_01" / "bw_models.json").read_text(encoding="utf-8"))
            self.assertEqual(p1["zone"], "kmod_bw_kino_tex_01")
            self.assertEqual(p1["mod_folder"], "bw_kino_tex_01")


class ResumeCrossCheck(unittest.TestCase):
    def _setup(self, td: Path, compiled_recorded, reports, total=2):
        build = td / "build"
        build.mkdir()
        proj = td / "proj" / "project.bo7.json"
        proj.parent.mkdir()
        proj.write_text("{}", encoding="utf-8")
        for i in reports:
            d = build / ("x%05d" % i)
            d.mkdir()
            (d / "native-model-report.json").write_text("{}", encoding="utf-8")
        (build / "progress.json").write_text(json.dumps(
            {"project": str(proj), "compiled": compiled_recorded, "total": total}), encoding="utf-8")
        models = [{"name": "m_a"}, {"name": "m_b"}]
        return build, proj, models

    def test_matching_count_is_trusted(self):
        with tempfile.TemporaryDirectory() as td:
            build, proj, models = self._setup(Path(td), 1, [0])
            pj, found, note = P.resume_checkpoint(build, models)
            self.assertEqual(pj, proj)
            self.assertEqual(found, {"m_a"})
            self.assertIn("checkpoint ok", note)

    def test_count_above_reports_is_not_trusted(self):
        with tempfile.TemporaryDirectory() as td:
            build, proj, models = self._setup(Path(td), 2, [0])
            pj, found, note = P.resume_checkpoint(build, models)
            self.assertIsNone(pj)
            self.assertEqual(found, set())
            self.assertIn("count mismatch", note)

    def test_count_below_reports_is_not_trusted(self):
        with tempfile.TemporaryDirectory() as td:
            build, proj, models = self._setup(Path(td), 1, [0, 1])
            pj, found, note = P.resume_checkpoint(build, models)
            self.assertIsNone(pj)
            self.assertEqual(found, set())
            self.assertIn("count mismatch", note)

    def test_total_mismatch_or_missing_project_is_not_trusted(self):
        with tempfile.TemporaryDirectory() as td:
            build, proj, models = self._setup(Path(td), 1, [0], total=3)
            pj, found, note = P.resume_checkpoint(build, models)
            self.assertIsNone(pj)
            self.assertIn("total", note)
        with tempfile.TemporaryDirectory() as td:
            build, proj, models = self._setup(Path(td), 1, [0])
            proj.unlink()
            pj, found, note = P.resume_checkpoint(build, models)
            self.assertIsNone(pj)
            self.assertIn("missing", note)


if __name__ == "__main__":
    unittest.main()
