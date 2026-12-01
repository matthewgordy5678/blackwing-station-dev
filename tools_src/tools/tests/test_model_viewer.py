"""Tests for the Blackwing Model Viewer (tools/model_viewer_core.py + model_viewer.pyw), no window opened.

    py -3.12 -m unittest tests.test_model_viewer -v          (from tools)
    py -3.12 -m unittest discover -s tests -p test_model_viewer.py

Builds a valid synthetic bundle (2 models: cube, wedge) and a broken copy in a fresh temp folder and checks
loading, LOD counts, the checks (PASS on the valid one, FAIL on the broken one: missing texture + a LOD triangle
count lie), the UV-collapse rule, LOD totals / view byte sizes, OBJ parsing, rendering and the CLI exit codes.
Everything is written inside tempfile.mkdtemp() folders and only those are removed. The game is never touched.
Ported from the second Model Viewer (owner upload 12-01): tests/make_test_bundle.py + test_model_viewer.py.
"""
import copy
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from importlib.machinery import SourceFileLoader

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
for p in (TOOLS, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np  # noqa: E402

import make_test_bundle as MTB  # noqa: E402
import model_viewer_core as core  # noqa: E402

STATIC_BUNDLE = os.path.join(HERE, "test_bundle", "bw_models")
CORE_PY = os.path.join(TOOLS, "model_viewer_core.py")
VIEWER_PYW = os.path.join(TOOLS, "model_viewer.pyw")


class ModelViewerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="bw_model_viewer_test_")
        cls.valid = MTB.make_bundle(os.path.join(cls.tmp, "valid"))
        cls.broken = MTB.make_broken_bundle(cls.valid, os.path.join(cls.tmp, "broken"))

    @classmethod
    def tearDownClass(cls):
        # only the folder this test made; refuse anything that is not under the temp dir
        tmp_root = os.path.normcase(os.path.realpath(tempfile.gettempdir()))
        mine = os.path.normcase(os.path.realpath(cls.tmp))
        if mine.startswith(tmp_root + os.sep) and os.path.basename(mine).startswith("bw_model_viewer_test_"):
            shutil.rmtree(cls.tmp, ignore_errors=True)

    @staticmethod
    def _json(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def _model(self, root, room):
        return core.load_model(os.path.join(root, room))

    # ---- discovery / loading
    def test_find_models_in_bundle(self):
        self.assertEqual([os.path.basename(d) for d in core.find_models(self.valid)], ["cube", "wedge"])
        self.assertEqual(len(core.find_models(os.path.dirname(self.valid))), 2)        # parent of bw_models
        self.assertEqual(len(core.find_models(os.path.join(self.valid, "cube"))), 1)   # single model folder

    def test_cube_lods(self):
        m = self._model(self.valid, "cube")
        self.assertEqual(m.kind, "bw_model")
        self.assertEqual(m.errors, [])
        self.assertEqual(len(m.lods), 2)
        self.assertEqual([(i["tris"], i["verts"]) for i in m.lod_info], [(4, 8), (2, 8)])
        self.assertEqual(len(m.lods[0]), 2)
        self.assertEqual(m.tris(0), 4)
        self.assertEqual(m.tris(1), 2)
        self.assertEqual(sorted(m.materials), ["iron", "wood"])
        self.assertEqual(m.boxes, [[0, 0, 0, 10, 10, 10]])
        self.assertTrue(os.path.isfile(m.materials["iron"]["png"]))
        self.assertEqual(self._model(self.valid, "wedge").tris(0), 4)

    def test_lod_drop(self):
        m = self._model(self.valid, "cube")
        self.assertIsNone(core.lod_drop(m, 0))
        pct, dropped = core.lod_drop(m, 1)
        self.assertAlmostEqual(pct, 50.0)
        self.assertEqual(dropped, 2)

    # ---- checks
    def test_valid_bundle_passes(self):
        for room in ("cube", "wedge"):
            rep = core.run_checks(self._model(self.valid, room))
            ok, summary = core.verdict(rep)
            self.assertTrue(ok, rep["bad"])
            self.assertTrue(rep["result"])
            self.assertTrue(summary.startswith("PASS"), summary)

    def test_static_test_bundle_passes(self):
        for d in core.find_models(STATIC_BUNDLE):
            rep = core.run_checks(core.load_model(d))
            self.assertTrue(rep["result"], (d, rep["bad"]))

    def test_broken_bundle_fails(self):
        rep = core.run_checks(self._model(self.broken, "cube"))
        ok, summary = core.verdict(rep)
        self.assertFalse(ok)
        self.assertTrue(summary.startswith("FAIL"), summary)
        blob = "\n".join(rep["bad"])
        self.assertIn("iron_col.png", blob)                                    # missing texture
        self.assertIn("999", blob)                                             # the LOD tri-count lie
        self.assertIn("index view is 12 bytes, expected 5994", blob)          # view byte size vs surface

    def test_lod_totals_vs_surface_sums(self):
        mesh = self._json(os.path.join(self.valid, "cube", "mesh.json"))
        self.assertEqual(core.mesh_json_problems(mesh), [])
        bad = copy.deepcopy(mesh)
        bad["lods"][1]["verts"] = 7                      # surfaces still sum to 8
        probs = core.mesh_json_problems(bad)
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("LOD1 verts in mesh.json is 7, sum of its surfaces is 8", probs[0])

    def test_view_byte_sizes(self):
        mesh = self._json(os.path.join(self.valid, "wedge", "mesh.json"))
        bad = copy.deepcopy(mesh)
        for v in bad["lods"][0]["views"]:
            if v["attr"] == "uv0":
                v["bytes"] += 8
        probs = core.mesh_json_problems(bad)
        self.assertTrue(any("uv0 view is 48 bytes, expected 40" in p for p in probs), probs)

    def test_uv_collapse_rule(self):
        flat = core.Surface("iron", [(0, 0, 0), (10, 0, 0), (0, 10, 0)], [(0.5, 0.5)] * 3, [(0, 1, 2)])
        self.assertEqual(core.uv_collapse_counts(flat), (1, 0))
        nan = core.Surface("iron", [(0, 0, 0), (10, 0, 0), (0, 10, 0)],
                           [(0, 0), (float("nan"), 0), (0, 1)], [(0, 1, 2)])
        self.assertEqual(core.uv_collapse_counts(nan)[1], 1)
        tiny = core.Surface("iron", [(0, 0, 0), (1e-4, 0, 0), (0, 1e-4, 0)], [(0.5, 0.5)] * 3, [(0, 1, 2)])
        self.assertEqual(core.uv_collapse_counts(tiny), (0, 0))      # no real 3D area -> not flagged
        nouv = core.Surface("iron", [(0, 0, 0), (10, 0, 0), (0, 10, 0)], None, [(0, 1, 2)])
        self.assertEqual(core.uv_collapse_counts(nouv), (0, 0))      # no UVs at all -> skipped
        self.assertEqual(core.uv_collapse_problems(self._model(self.valid, "cube")), [])
        m = self._model(self.valid, "cube")
        m.lods[0].append(flat)
        probs = core.uv_collapse_problems(m)
        self.assertEqual(len(probs), 1)
        self.assertIn("1 collapsed UV triangle", probs[0])

    def test_uv_collapse_is_a_warning(self):
        m = self._model(self.valid, "cube")
        m.lods[0][0].uv[:] = 0.5                         # collapse every UV of the first surface
        rep = core.run_checks(m)
        self.assertTrue(rep["result"], rep["bad"])
        self.assertTrue(any("UV-collapse" in w for w in rep["warn"]), rep["warn"])

    # ---- OBJ + rendering
    def test_parse_obj(self):
        obj = os.path.join(self.tmp, "orig.obj")
        with open(obj, "w", encoding="utf-8") as f:
            f.write("usemtl iron\nv 0 0 0\nv 10 0 0\nv 10 10 0\nv 0 10 0\n"
                    "vt 0 0\nvt 1 0\nvt 1 1\nvt 0 1\nf 1/1 2/2 3/3\nf 1/1 3/3 4/4\n")
        m = core.load_obj(obj)
        self.assertEqual(m.kind, "obj")
        self.assertEqual(m.tris(0), 2)
        self.assertEqual(list(m.materials), ["iron"])

    def test_render(self):
        m = self._model(self.valid, "wedge")
        cam = core.Camera()
        cam.frame(m.bounds(0))
        img, drawn = core.render(core.Scene(m, 0), cam, 320, 240, boxes=True, label="test")
        self.assertEqual(img.size, (320, 240))
        self.assertGreater(drawn, 0)
        self.assertGreater(len(set(np.asarray(img).reshape(-1, 3)[:, 0].tolist())), 3)

    def test_viewer_module_imports(self):
        loader = SourceFileLoader("model_viewer_gui_test", VIEWER_PYW)
        spec = importlib.util.spec_from_loader("model_viewer_gui_test", loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)                          # no Tk window: only main() makes one
        self.assertTrue(hasattr(mod, "Viewer"))
        self.assertIn("drop", mod.lod_label(self._model(self.valid, "cube"), 1))

    # ---- CLI exit codes
    def _cli(self, *args):
        return subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=180)

    def test_cli_valid_exit_0(self):
        r = self._cli(CORE_PY, "check", self.valid)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("model_viewer: PASS", r.stdout)

    def test_cli_broken_exit_1(self):
        r = self._cli(CORE_PY, "check", self.broken)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("model_viewer: FAIL", r.stdout)
        self.assertIn("iron_col.png", r.stdout)

    def test_cli_nothing_found_exit_2(self):
        empty = os.path.join(self.tmp, "empty")
        os.makedirs(empty, exist_ok=True)
        r = self._cli(CORE_PY, "check", empty)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_viewer_pyw_check_mode(self):
        r = self._cli(VIEWER_PYW, "check", self.broken, "--quiet")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        r = self._cli(VIEWER_PYW, "check", self.valid, "--quiet")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
