"""Unit tests for tools/bw_lua_lint.py (offline, read-only)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import bw_lua_lint as L  # noqa: E402


class LuaLintTests(unittest.TestCase):
    def test_valid_lua_with_comments_and_long_strings_passes(self):
        src = """
        -- line comment with fake if function ( [ {
        --[[ block comment with unclosed end ) ]]
        local s = [=[ long string with function() end ) ]=]
        local t = { a = "str with ) and end", b = 'single \\' end' }
        do
          local ok = pcall(function()
            for _, x in ipairs({1, 2}) do
              while x > 0 do
                repeat
                  x = x - 1
                until x == 0
              end
            end
          end)
        end
        """
        self.assertEqual(L.lint_lua_source(src), [])

    def test_catches_missing_end_before_closing_paren_survival_bug(self):
        broken = """
        local ok = pcall(function()
          for _, spec in ipairs(ROWS) do
            if spec.id then
              publish(spec)
            end
          end)
        """
        errs = L.lint_lua_source(broken)
        self.assertTrue(errs)
        self.assertIn("unexpected ')'", errs[0]["message"])

    def test_catches_unterminated_string_and_long_comment(self):
        self.assertTrue(L.lint_lua_source('local s = "oops\n'))
        self.assertTrue(L.lint_lua_source("--[[ unclosed comment"))

    def test_property_access_named_like_keyword_not_flagged(self):
        src = "local x = obj.end_time + obj:do_thing()\n"
        self.assertEqual(L.lint_lua_source(src), [])

    def test_kronos_root_respects_mods_json_enabled_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "mods" / "good_mod" / "lua").mkdir(parents=True)
            (root / "mods" / "bad_disabled" / "lua").mkdir(parents=True)
            (root / "mods" / "good_mod" / "lua" / "ok.lua").write_text("do local x = 1 end\n", encoding="utf-8")
            (root / "mods" / "bad_disabled" / "lua" / "bad.lua").write_text("function f()\n", encoding="utf-8")
            (root / "mods.json").write_text(
                json.dumps({"enabled": {"good_mod": True, "bad_disabled": False}}),
                encoding="utf-8",
            )
            rep_en = L.lint_kronos_root(root, all_mods=False)
            self.assertTrue(rep_en["ok"])
            self.assertEqual(rep_en["checked"], 1)

            rep_all = L.lint_kronos_root(root, all_mods=True)
            self.assertFalse(rep_all["ok"])
            self.assertEqual(rep_all["failed"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
