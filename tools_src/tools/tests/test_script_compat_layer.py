from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native.script_compat_layer import analyze_external_calls, classify_gameplay_call, translate_bo3_gsc_to_bo7, _translate  # noqa: E402


class ScriptCompatibilityEvidenceTests(unittest.TestCase):
    def test_gameplay_categories_are_conservative_labels_not_equivalences(self):
        source = (
            "function main() {\n"
            "  trap::activate_trap();\n"
            "  special_round::begin();\n"
            "  boss::start_boss();\n"
            "  zm_music::play_song();\n"
            "  easter_egg::complete_step();\n"
            "  helper::run();\n"
            "}\n"
        )
        report = analyze_external_calls(source)
        by_symbol = {row["source_symbol"]: row for row in report["calls"]}
        expected = {
            "trap::activate_trap": ["trap"],
            "special_round::begin": ["special_round"],
            "boss::start_boss": ["boss"],
            "zm_music::play_song": ["song"],
            "easter_egg::complete_step": ["easter_egg_step"],
            "helper::run": [],
        }
        for symbol, categories in expected.items():
            self.assertEqual(by_symbol[symbol]["gameplay_categories"], categories)
            self.assertFalse(by_symbol[symbol]["category_semantics_verified"])
        self.assertEqual(report["gameplay_category_counts"], {
            "trap": 1, "special_round": 1, "boss": 1, "song": 1, "easter_egg_step": 1,
        })
        self.assertEqual(report["verified_gameplay_mapping_count"], 0)
        self.assertEqual(classify_gameplay_call("zm_misc::activate_switch"), [])

    def test_each_gameplay_category_translates_only_with_explicit_catalog_evidence(self):
        source_calls = {
            "trap::activate_trap": "bo7_trap::activate",
            "special_round::begin": "bo7_round::begin_special",
            "boss::start_boss": "bo7_boss::start",
            "zm_music::play_song": "bo7_music::play_song",
            "easter_egg::complete_step": "bo7_quest::complete_step",
        }
        categories = {
            "trap::activate_trap": "trap",
            "special_round::begin": "special_round",
            "boss::start_boss": "boss",
            "zm_music::play_song": "song",
            "easter_egg::complete_step": "easter_egg_step",
        }
        with tempfile.TemporaryDirectory() as temp:
            catalog = Path(temp) / "catalog.json"
            catalog.write_text(json.dumps({
                "schema": "blackwing.gsc_translation_catalog/1",
                "mappings": {
                    source: {
                        "target_symbol": target,
                        "gameplay_category": categories[source],
                        "evidence_ref": "verified-evidence.md#" + categories[source],
                        "regression_fixture": "tools/tests/fixtures/script_compat/" + categories[source] + ".gsc",
                    }
                    for source, target in source_calls.items()
                },
            }), encoding="utf-8")
            source = "function main() {\n" + "\n".join(f"  {symbol}();" for symbol in source_calls) + "\n}\n"
            report = _translate(source, str(catalog))
        self.assertEqual(report["verified_gameplay_mapping_count"], 5)
        self.assertEqual(report["verified_mapping_count"], 5)
        for target in source_calls.values():
            self.assertIn(target + "()", report["translated_gsc"])
        self.assertTrue(all(row.get("catalog_gameplay_category") in categories.values()
                            for row in report["verified_api_mappings_applied"]))

    def test_gameplay_mapping_without_matching_category_is_not_applied(self):
        source = "function main() { trap::activate_trap(); }\n"
        with tempfile.TemporaryDirectory() as temp:
            catalog = Path(temp) / "catalog.json"
            catalog.write_text(json.dumps({"mappings": {"trap::activate_trap": {
                "target_symbol": "bo7_trap::activate",
                "evidence_ref": "verified-evidence.md#trap",
                "regression_fixture": "fixture.gsc",
            }}}), encoding="utf-8")
            report = _translate(source, str(catalog))
        self.assertIn("trap::activate_trap()", report["translated_gsc"])
        self.assertEqual(report["api_findings"][0]["status"], "catalog_gameplay_category_missing")
        self.assertEqual(report["verified_gameplay_mapping_count"], 0)

        with tempfile.TemporaryDirectory() as temp:
            catalog = Path(temp) / "catalog.json"
            catalog.write_text(json.dumps({"mappings": {"trap::activate_trap": {
                "target_symbol": "bo7_trap::activate",
                "gameplay_category": "boss",
                "evidence_ref": "verified-evidence.md#boss",
                "regression_fixture": "fixture.gsc",
            }}}), encoding="utf-8")
            mismatch = _translate(source, str(catalog))
        self.assertIn("trap::activate_trap()", mismatch["translated_gsc"])
        self.assertEqual(mismatch["api_findings"][0]["status"], "catalog_gameplay_category_mismatch")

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
