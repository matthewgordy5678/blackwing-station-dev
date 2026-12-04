"""Tests for the FX & Lighting Maker (tools/fx_plan.py + tools/fx_lighting_maker.pyw), Muse 12-01, merged by main PC.

    py -3.12 -m unittest tools/tests/test_fx_lighting_maker.py -v      (from blackwing_bo7_prototype)

Runs against the REAL tools/map_mood.py (BW_MAP_MOOD_PATH overrides) with the sample data in
data/fx_plans/map_moods_sample.json, plus the real data/map_moods.json. When acts.exe is on this PC the sample
mood block is compiled (GetZero must be 0). Headless: no tkinter import in this file or in fx_plan.py.
"""

import copy
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                  # tools\
WORKBENCH = os.path.dirname(ROOT)
sys.path.insert(0, ROOT)

import fx_plan  # noqa: E402


def load_fixture_mood():
    """map_mood.py: env override, else the real tools\\map_mood.py."""
    path = os.environ.get("BW_MAP_MOOD_PATH") or os.path.join(ROOT, "map_mood.py")
    return fx_plan.load_mood_module(path), path


MOOD_MOD, MOOD_PATH = load_fixture_mood()
SAMPLE_DATA_PATH = os.path.join(WORKBENCH, "data", "fx_plans", "map_moods_sample.json")
SAMPLE_PLAN_PATH = os.path.join(WORKBENCH, "data", "fx_plans", "imp_example.json")
REAL_DATA_PATH = os.path.join(WORKBENCH, "data", "map_moods.json")


def sample_data():
    with open(SAMPLE_DATA_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def sample_plan():
    with open(SAMPLE_PLAN_PATH, encoding="utf-8") as fh:
        return json.load(fh)


class MoodModuleTests(unittest.TestCase):
    def test_fixture_loaded(self):
        self.assertIsNotNone(MOOD_MOD, "no map_mood.py found at %s" % MOOD_PATH)

    def test_sample_data_passes_repo_validate(self):
        """The bundled sample data has zero errors under map_mood.validate()."""
        rows = MOOD_MOD.validate(sample_data())
        errors = [r for r in rows if r[0] == "error"]
        self.assertEqual(errors, [], "sample data errors: %s" % (errors,))

    def test_preset_roundtrip_all_samples(self):
        """Every sample preset: resolve -> gsc_for -> gsc_usings, and the
        block names the right function and carries the preset's fields."""
        data = sample_data()
        for name in sorted(data["presets"]):
            with self.subTest(preset=name):
                n, preset = MOOD_MOD.resolve(name, data)
                self.assertEqual(n, name)
                block = MOOD_MOD.gsc_for(name, "imp_example", data)
                self.assertIn("gp_imp_example_mood(on)", block)
                self.assertIn("gp_imp_example_mood(level.gp_imp_example_want)",
                              block.splitlines()[0])
                for key in ("bank", "vision", "sun", "sundir", "pfx"):
                    if key not in preset:
                        continue
                    if key == "bank":
                        # bank is a {host: number} map; the GSC emits the host
                        # name and the bank number separately.
                        for host, num in preset["bank"].items():
                            self.assertIn('"%s"' % host, block)
                            self.assertIn("(%s, 2)" % num, block)
                    elif key in ("sun", "sundir"):
                        for v in preset[key]:
                            # map_mood formats numbers like its _fmt(): "1.0" -> "1"
                            fmt = ("%.3f" % float(v)).rstrip("0").rstrip(".") or "0"
                            self.assertIn(fmt, block)
                    else:
                        self.assertIn(str(preset[key]), block)
                usings = MOOD_MOD.gsc_usings(name, data)
                if "bank" in preset or "sun" in preset:
                    self.assertIn(r"scripts\common\lighting_pbg", usings)
                if "vision" in preset:
                    self.assertIn(r"scripts\mp\zm\systems\zm_lighting_visionset",
                                  usings)

    def test_preset_for_map_prefix(self):
        data = sample_data()
        self.assertEqual(MOOD_MOD.preset_for_map("imp_example", data),
                         "sample_dusk")
        self.assertIsNone(MOOD_MOD.preset_for_map("imp_unknown_map", data))

    def test_wish_keys_never_emitted(self):
        """A preset's wish dict is reported by validate() but never appears
        in the GSC block."""
        data = sample_data()
        rows = MOOD_MOD.validate(data)
        self.assertTrue(any("wish" in t for _lv, _w, t in rows),
                        "validate() should mention the wish key")
        block = MOOD_MOD.gsc_for("sample_dusk", "imp_example", data)
        self.assertNotIn("fog", block)

    def test_sample_mood_compiles_getzero_0(self):
        """With acts.exe on this PC: the sample_dusk block (what Export mood GSC writes) compiles with GetZero 0.
        Without acts: compile_check skips (ok None) and says why."""
        data = sample_data()
        txt = MOOD_MOD.gsc_test_file("sample_dusk", "imp_example", data)
        res = MOOD_MOD.compile_check(txt, "fxmaker_sample_dusk", MOOD_MOD.gsc_usings("sample_dusk", data))
        if res["ok"] is None:
            self.assertIn("acts.exe", res["log"])
            self.skipTest("acts.exe not on this PC")
        self.assertTrue(res["ok"], res["log"])
        self.assertEqual(res["getzero"], 0)

    def test_real_presets_validate_in_maker(self):
        """Every preset in the real data\\map_moods.json (incl. Mustafar's 'amb') passes the maker's own checks."""
        if not os.path.isfile(REAL_DATA_PATH):
            self.skipTest("no data/map_moods.json")
        data = MOOD_MOD.load(REAL_DATA_PATH)
        for name in sorted(data["presets"]):
            with self.subTest(preset=name):
                plan = fx_plan.new_plan("imp_mustafar", name)
                errs = [r for r in fx_plan.validate_plan(plan, data, MOOD_MOD) if r[0] == "error"]
                self.assertEqual(errs, [])
                prev = fx_plan.build_preview(plan, data, MOOD_MOD)
                self.assertIsNotNone(prev["gsc"], prev["gsc_note"])


class PlanValidationTests(unittest.TestCase):
    def test_sample_plan_valid(self):
        rows = fx_plan.validate_plan(sample_plan(), sample_data(), MOOD_MOD)
        errors = [r for r in rows if r[0] == "error"]
        self.assertEqual(errors, [], "sample plan errors: %s" % (errors,))

    def test_refuse_unknown_preset_name(self):
        plan = sample_plan()
        plan["preset"] = "no_such_preset"
        rows = fx_plan.validate_plan(plan, sample_data(), MOOD_MOD)
        self.assertTrue(any(r[0] == "error" and "no_such_preset" in r[2]
                            for r in rows))

    def test_refuse_unknown_preset_field(self):
        """A preset carrying a field outside bank/vision/sun/sundir/pfx
        (+ title / wish / *_status) is refused, even if it looks plausible."""
        data = sample_data()
        data = copy.deepcopy(data)
        data["presets"]["bad"] = {"title": "Bad", "fog": [1, 2, 3],
                                  "bank": {"zm_sat_example": 2}}
        plan = sample_plan()
        plan["preset"] = "bad"
        rows = fx_plan.validate_plan(plan, data, MOOD_MOD)
        self.assertTrue(any(r[0] == "error" and "'fog'" in r[2] for r in rows),
                        "rows: %s" % (rows,))

    def test_refuse_unsafe_map_key(self):
        plan = sample_plan()
        plan["map_key"] = "Imp Example!"  # safe_key() would rename it
        rows = fx_plan.validate_plan(plan, sample_data(), MOOD_MOD)
        self.assertTrue(any(r[0] == "error" and "GSC-safe" in r[2]
                            for r in rows))

    def test_spot_lamp_shape_errors(self):
        plan = sample_plan()
        plan["spots"] = [{"id": "s1", "x": 0, "y": 0, "effect": "fog",
                          "intensity": 1.5}]           # > 1
        plan["lamps"] = [{"id": "l1", "x": 0, "y": 0,
                          "color": [1.0, 0.5], "radius": -5}]
        rows = fx_plan.validate_plan(plan, sample_data(), MOOD_MOD)
        errs = [r for r in rows if r[0] == "error"]
        self.assertTrue(any("intensity" in t for _l, _w, t in errs))
        self.assertTrue(any("color" in t for _l, _w, t in errs))
        self.assertTrue(any("radius" in t for _l, _w, t in errs))

    def test_duplicate_ids_refused(self):
        plan = sample_plan()
        plan["spots"].append({"id": "spot_entry", "x": 1, "y": 1,
                              "effect": "fog", "intensity": 0.5})
        rows = fx_plan.validate_plan(plan, sample_data(), MOOD_MOD)
        self.assertTrue(any(r[0] == "error" and "duplicate" in r[2]
                            for r in rows))

    def test_unproven_labels_always_present(self):
        rows = fx_plan.validate_plan(sample_plan(), sample_data(), MOOD_MOD)
        text = " ".join(t for _l, _w, t in rows)
        self.assertIn("plan-only", text)

    def test_plan_roundtrip(self):
        plan = sample_plan()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "plan.json")
            fx_plan.save_plan(plan, path)
            back = fx_plan.load_plan(path)
        self.assertEqual(back, plan)

    def test_load_plan_rejects_wrong_format(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "bad.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"format": "something-else"}, fh)
            with self.assertRaises(ValueError):
                fx_plan.load_plan(path)


class PreviewTests(unittest.TestCase):
    def test_preview_output_sample(self):
        prev = fx_plan.build_preview(sample_plan(), sample_data(), MOOD_MOD)
        self.assertEqual(prev["errors"], 0)
        self.assertEqual(prev["preset_name"], "sample_dusk")
        self.assertEqual(prev["counts"], {"spots": 2, "lamps": 2, "ambience": 1})
        # Sun colour swatch: sample_dusk sun [0.9, 0.5, 0.25] -> #e68040
        self.assertEqual(prev["sun_hex"], "#e68040")
        # Text summary carries the preset fields and the validation verdict.
        self.assertIn("sample_dusk", prev["text"])
        self.assertIn("VALIDATION (0 error(s))", prev["text"])
        # Diagram has both spots and both lamps, in plan units.
        self.assertEqual(len(prev["diagram"]["spots"]), 2)
        self.assertEqual(len(prev["diagram"]["lamps"]), 2)
        ids = [s["id"] for s in prev["diagram"]["spots"]]
        self.assertEqual(ids, ["spot_entry", "spot_courtyard"])
        # Unproven warnings name all three plan-only sections.
        joined = " | ".join(prev["unproven"])
        self.assertIn("spots", joined)
        self.assertIn("lamps", joined)
        self.assertIn("ambience", joined)

    def test_preview_gsc_is_mood_only(self):
        """The preview GSC comes from map_mood and contains no trace of the
        plan-only sections: no spot / lamp / ambience content."""
        prev = fx_plan.build_preview(sample_plan(), sample_data(), MOOD_MOD)
        self.assertIsNotNone(prev["gsc"])
        self.assertIn("gp_imp_example_mood(on)", prev["gsc"])
        for needle in ("spot_entry", "lamp_entry", "amb_sample",
                       "embers", "fog"):
            self.assertNotIn(needle, prev["gsc"])

    def test_preview_refuses_gsc_without_module(self):
        prev = fx_plan.build_preview(sample_plan(), sample_data(), None)
        self.assertIsNone(prev["gsc"])
        self.assertIn("not loaded", prev["gsc_note"])
        # Plan-only preview still works without the module.
        self.assertEqual(prev["counts"]["spots"], 2)

    def test_preview_refuses_gsc_on_errors(self):
        plan = sample_plan()
        plan["preset"] = "no_such_preset"
        prev = fx_plan.build_preview(plan, sample_data(), MOOD_MOD)
        self.assertIsNone(prev["gsc"])
        self.assertGreater(prev["errors"], 0)

    def test_diagram_bounds_cover_points(self):
        plan = sample_plan()
        d = fx_plan.diagram_items(plan)
        b = d["bounds"]
        for s in plan["spots"] + plan["lamps"]:
            self.assertTrue(b["x_min"] <= s["x"] <= b["x_max"])
            self.assertTrue(b["y_min"] <= s["y"] <= b["y_max"])

    def test_diagram_empty_plan_defaults(self):
        d = fx_plan.diagram_items(fx_plan.new_plan())
        self.assertEqual(d["spots"], [])
        self.assertEqual(d["lamps"], [])
        self.assertEqual(d["bounds"]["x_min"], -10.0)


class NoDuplicatedEmitTests(unittest.TestCase):
    EMIT_MARKERS = ("lighting_pbg::", "setsuncolorandintensity",
                    "setsundirection", "pbgpostfxbundle",
                    "zm_lighting_visionset::")

    def test_fx_plan_has_no_gsc_emission(self):
        with open(os.path.join(ROOT, "fx_plan.py"), encoding="utf-8") as fh:
            src = fh.read()
        for m in self.EMIT_MARKERS:
            self.assertNotIn(m, src, "fx_plan.py duplicates map_mood emission: %s" % m)

    def test_window_has_no_gsc_emission(self):
        with open(os.path.join(ROOT, "fx_lighting_maker.pyw"),
                  encoding="utf-8") as fh:
            src = fh.read()
        for m in self.EMIT_MARKERS:
            self.assertNotIn(m, src, "pyw duplicates map_mood emission: %s" % m)

    def test_window_compiles_and_imports_headless_core(self):
        import py_compile
        py_compile.compile(os.path.join(ROOT, "fx_lighting_maker.pyw"),
                           doraise=True)
        py_compile.compile(os.path.join(ROOT, "fx_plan.py"), doraise=True)


if __name__ == "__main__":
    unittest.main()
