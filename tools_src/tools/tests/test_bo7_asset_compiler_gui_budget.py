"""The Asset Compiler GUI forwards budget controls to the shared package API."""
from __future__ import annotations

import importlib.machinery
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

_loader = importlib.machinery.SourceFileLoader("bw_asset_compiler_gui_test", str(TOOLS / "bo7_asset_compiler.pyw"))
_spec = importlib.util.spec_from_loader(_loader.name, _loader)
GUI = importlib.util.module_from_spec(_spec)
_loader.exec_module(GUI)


class Var:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value


class Log:
    def __init__(self):
        self.value = ""

    def delete(self, *_args):
        self.value = ""

    def insert(self, _where, text):
        self.value += text


def fake_app(budget=""):
    return SimpleNamespace(
        name_v=Var("fixture"), model_v=Var("model.glb"), out_v=Var("out"),
        tex_v=Var(""), gdt_v=Var(""), lod_profile_v=Var("performance"),
        lod_budget_v=Var(budget), log=Log(),
    )


class AssetCompilerGuiBudgetTests(unittest.TestCase):
    def test_registered_exe_bundles_shared_model_converter_profile_api(self):
        builder_path = TOOLS / "build_all_exes.py"
        builder_loader = importlib.machinery.SourceFileLoader("bw_asset_build_all_exes_test", str(builder_path))
        builder_spec = importlib.util.spec_from_loader(builder_loader.name, builder_loader)
        build_all_exes = importlib.util.module_from_spec(builder_spec)
        builder_loader.exec_module(build_all_exes)

        entry = next(row for row in build_all_exes.load_registry() if row.get("id") == "bo7_asset_compiler")
        plan = build_all_exes.plan(entry)
        self.assertEqual(plan["missing"], [])
        self.assertIn("model_convert", plan["hidden"])
        self.assertIn(str(TOOLS / "model_convert.py"), [source for source, _dest in plan["datas"]])

    def test_gui_forwards_profile_and_optional_triangle_budget(self):
        app = fake_app("1200")
        result = {
            "out_dir": "out", "geometry_budget": {
                "lod_profile": "performance", "lod0_budget_status": "within_budget",
                "source_geometry": {"triangle_count": 300},
            },
        }
        with patch.object(GUI, "compile_model_package", return_value=result) as compile_call, \
             patch.object(GUI.messagebox, "showinfo") as info:
            GUI.AssetCompilerApp._run(app)
        self.assertEqual(compile_call.call_args.kwargs["lod_profile"], "performance")
        self.assertEqual(compile_call.call_args.kwargs["lod0_triangle_budget"], 1200)
        self.assertIn("No LOD geometry was generated", info.call_args.args[1])

    def test_blank_budget_is_unset(self):
        app = fake_app("")
        result = {"out_dir": "out", "geometry_budget": {}}
        with patch.object(GUI, "compile_model_package", return_value=result) as compile_call, \
             patch.object(GUI.messagebox, "showinfo"):
            GUI.AssetCompilerApp._run(app)
        self.assertIsNone(compile_call.call_args.kwargs["lod0_triangle_budget"])

    def test_invalid_budget_fails_before_compilation(self):
        app = fake_app("0")
        with patch.object(GUI, "compile_model_package") as compile_call, \
             patch.object(GUI.messagebox, "showerror") as error:
            GUI.AssetCompilerApp._run(app)
        compile_call.assert_not_called()
        self.assertIn("positive whole number", error.call_args.args[1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
