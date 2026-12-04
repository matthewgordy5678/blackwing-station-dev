from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native.script_compat_layer import analyze_external_calls, translate_bo3_gsc_to_bo7, _translate  # noqa: E402


class ScriptCompatibilityEvidenceTests(unittest.TestCase):
    def test_finds_external_calls_with_original_locations_and_ignores_comments_strings_and_local_calls(self):
        source = (
            "#namespace kino;\n"
            "function main()\n"
            "{\n"
            "    // fake::comment_call();\n"
            "    self fake::special(1);\n"
            "    text = \"fake::string_call()\";\n"
            "    level flag::wait_till(\"ready\");\n"
            "    helper();\n"
            "}\n"
            "function helper() { }\n"
        )
        report = analyze_external_calls(source)
        self.assertEqual(
            [(row["source_symbol"], row["line"]) for row in report["calls"]],
            [("fake::special", 5), ("flag::wait_till", 7)],
        )
        self.assertEqual(report["unverified_call_count"], 2)
        self.assertFalse(report["semantic_equivalence_inferred"])

    def test_unverified_gameplay_call_is_left_unchanged_and_warned(self):
        source = 'function main() { level flag::wait_till("door_open"); }\n'
        report = translate_bo3_gsc_to_bo7(source)
        self.assertIn('level flag::wait_till("door_open")', report["translated_gsc"])
        self.assertEqual(report["unverified_call_count"], 1)
        self.assertEqual(report["api_findings"][0]["status"], "no_verified_equivalent")
        self.assertIn("original line numbers", report["warnings"][0])
        self.assertFalse(report["verified_in_game"])

    def test_known_source_macro_is_expanded_but_not_counted_as_engine_api(self):
        source = "#namespace demo;\nfunction main() { if (IS_TRUE(flag)) { } }\n"
        report = translate_bo3_gsc_to_bo7(source)
        self.assertIn("(isdefined(flag) && flag)", report["translated_gsc"])
        self.assertEqual(report["unverified_call_count"], 0)
        self.assertEqual(report["api_findings"][0]["status"], "source_macro_expansion")
        self.assertTrue(report["api_findings"][0]["translation_applied"])

    def test_only_complete_evidence_catalog_entry_renames_exact_call_site(self):
        source = 'function main() { old_api(); // old_api()\n text = "old_api()"; }\n'
        with tempfile.TemporaryDirectory() as temp:
            catalog = Path(temp) / "catalog.json"
            catalog.write_text(json.dumps({
                "schema": "blackwing.gsc_translation_catalog/1",
                "mappings": {"old_api": {
                    "target_symbol": "level::known_api",
                    "evidence_ref": "evidence/live-test.md#case-1",
                    "regression_fixture": "tools/tests/fixtures/script_compat/old_api.gsc",
                }},
            }), encoding="utf-8")
            report = _translate(source, str(catalog))
        self.assertIn("level::known_api()", report["translated_gsc"])
        self.assertIn("// old_api()", report["translated_gsc"])
        self.assertIn('"old_api()"', report["translated_gsc"])
        self.assertEqual(report["verified_mapping_count"], 1)
        self.assertEqual(report["verified_api_mappings_applied"][0]["line"], 1)
        self.assertFalse(report["verified_in_game"])

    def test_incomplete_catalog_row_is_not_applied(self):
        source = "function main() { old_api(); }\n"
        with tempfile.TemporaryDirectory() as temp:
            catalog = Path(temp) / "catalog.json"
            catalog.write_text(json.dumps({"mappings": {"old_api": {"target_symbol": "new_api"}}}),
                               encoding="utf-8")
            report = _translate(source, str(catalog))
        self.assertIn("old_api()", report["translated_gsc"])
        self.assertEqual(report["api_findings"][0]["status"], "catalog_entry_incomplete")
        self.assertEqual(report["verified_mapping_count"], 0)

    def test_stock_name_observation_is_not_semantic_equivalence(self):
        source = "function main() { stock_api(); }\n"
        with tempfile.TemporaryDirectory() as temp:
            api_db = Path(temp) / "bo7_api.json"
            api_db.write_text(json.dumps({
                "names": {"hash_api": "stock_api"},
                "spaces": {"hash_ns": "engine_space"},
                "functions": {"hash_ns": {"hash_api": {"z": ["srv_test"]}}},
                "builtins": {},
            }), encoding="utf-8")
            catalog = Path(temp) / "catalog.json"
            catalog.write_text(json.dumps({"mappings": {}}), encoding="utf-8")
            report = _translate(source, str(catalog), str(api_db))
        finding = report["api_findings"][0]
        self.assertEqual(finding["status"], "same_name_seen_semantics_unverified")
        self.assertEqual(finding["stock_name_evidence"]["zones"], ["srv_test"])
        self.assertFalse(finding["stock_name_evidence"]["semantics_verified"])
        self.assertIn("stock_api()", report["translated_gsc"])
        self.assertEqual(report["unverified_call_count"], 1)


if __name__ == "__main__":
    unittest.main()
