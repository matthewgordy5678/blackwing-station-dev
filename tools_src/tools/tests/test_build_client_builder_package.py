import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools import build_all_exes


class ClientBuilderPackageBuildTests(unittest.TestCase):
    def test_builder_exe_includes_the_separate_client_source_package(self):
        entry = next(row for row in build_all_exes.load_registry()
                     if row.get("id") == "blackwing_client_builder")
        plan = build_all_exes.plan(entry)
        self.assertEqual(plan["missing"], [])
        self.assertEqual(entry.get("smoke_args"), ["--bw-self-test"])
        self.assertIn(str((ROOT.parent / "blackwing_client").resolve()),
                      [str(Path(p).resolve()) for p in plan["python_paths"]])
        destinations = {dest.replace("\\", "/") for _src, dest in plan["datas"]}
        self.assertTrue({"blackwing_client/__init__.py", "blackwing_client/app.py",
                         "blackwing_client/core.py", "blackwing_client/companion.py"}.issubset(destinations))
        self.assertTrue(all(Path(src).is_file() for src, _dest in plan["datas"]))

    def test_builder_command_passes_external_package_search_path(self):
        entry = next(row for row in build_all_exes.load_registry()
                     if row.get("id") == "blackwing_client_builder")
        plan = build_all_exes.plan(entry)
        spec = Path(plan["spec"]).read_text(encoding="utf-8")
        self.assertIn('"blackwing_client.companion"', spec)
        self.assertIn("registry.get(\"package_files\")", spec)
        self.assertIn("SPECPATH", spec)
        self.assertNotIn(r'C:\BO7 Kronos\blackwing_client', spec)


if __name__ == "__main__":
    unittest.main()
