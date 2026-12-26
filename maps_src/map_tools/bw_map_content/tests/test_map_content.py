"""Tests for bw_map_content.py v2 — run against the REAL current
sibling tools (batch 2 sources: map_clear_replace.py with the live
protections, map_remove_hide.py), copied beside the wrapper in a
temp dir, the way they will sit in tools_src/tools."""
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
BATCH2 = (Path(__file__).resolve().parent.parent.parent / "batch2"
          / "src" / "tools_src" / "tools")
FIXTURE = (Path(__file__).resolve().parent.parent.parent / "map_hide"
           / "examples" / "ashes_blank_host.json")


def load():
    spec = importlib.util.spec_from_file_location(
        "frontdoor", PKG / "bw_map_content.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mc = load()


class FallbackSafetyTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_fallback_finds_only_plain_props(self):
        # v3: the fountain centre has NO model — protected since v3
        # (the in-game clear only deletes an exact model match), so
        # the honest count on this fixture is 5, not v2's 6.
        cand = [e["id"] for e in self.data["entities"]
                if mc.classify(e)[0] == "CANDIDATE"]
        self.assertEqual(len(cand), 5)
        self.assertNotIn("ashes_fountain_center", cand)

    def test_fallback_protects_noteworthy_and_empty_model(self):
        nw = {"id": "n", "classname": "script_model", "kind": "prop",
              "model": "potted_plant", "script_noteworthy": "quest_bit"}
        self.assertEqual(mc.classify(nw)[0], "PROTECTED")
        em = {"id": "e", "classname": "script_model", "kind": "prop",
              "model": None}
        self.assertEqual(mc.classify(em)[0], "PROTECTED")

    def test_live_judges_entities_without_erasable(self):
        mc.HERE = BATCH2
        live = mc.load_live_protected_reason()
        if live is None:
            self.skipTest("real map_clear_replace.py not available")
        bare = {"id": "b", "classname": "script_model", "kind": "prop",
                "model": "potted_plant"}
        verdict, why = mc.classify(bare, live)
        self.assertEqual(verdict, "PROTECTED")
        self.assertIn("not a script entity", why)

    def test_live_rules_take_over_when_fields_present(self):
        mc.HERE = BATCH2  # the real tools live there in this dev layout
        live = mc.load_live_protected_reason()
        if live is None:
            self.skipTest("real map_clear_replace.py not beside the wrapper")
        door = {"id": "d", "erasable": True, "kind": "door",
                "model": "x", "classname": "script_model"}
        verdict, why = mc.classify(door, live)
        self.assertEqual(verdict, "PROTECTED")
        self.assertIn("live remover", why)
        prop = {"id": "p", "erasable": True, "kind": "prop",
                "model": "potted_plant", "classname": "script_model"}
        self.assertEqual(mc.classify(prop, live)[0], "CANDIDATE")


class RoutingTests(unittest.TestCase):
    """Run the wrapper as a subprocess in a temp dir with the real
    sibling tools copied in (plus the one helper the remover imports
    optionally)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        shutil.copy(PKG / "bw_map_content.py", self.dir)
        for name in ("map_clear_replace.py", "map_remove_hide.py",
                     "bw_paths.py"):
            src = BATCH2 / name
            if src.exists():
                shutil.copy(src, self.dir)

    def run_cli(self, *argv):
        return subprocess.run(
            [sys.executable, str(self.dir / "bw_map_content.py"), *argv],
            capture_output=True, text=True, timeout=120)

    def test_tools_lists_both_siblings(self):
        r = self.run_cli("tools")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("map_remove_hide.py", r.stdout)
        self.assertIn("map_clear_replace.py", r.stdout)
        self.assertNotIn("MISSING", r.stdout)

    def test_remove_all_refuses_without_yes_delete(self):
        r = self.run_cli("remove-all", "--host", "zm_sat_firefly",
                         "--out", str(self.dir / "p.json"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("--yes-delete", r.stdout)

    def test_clear_gsc_refuses_without_yes_delete(self):
        r = self.run_cli("clear", "gsc", "--plan", "x.json")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--yes-delete", r.stdout)

    def test_hide_routes_to_remove_hide(self):
        # `list` on an unknown host exercises the real tool's own
        # behaviour (empty list / its error), proving the route ran.
        r = self.run_cli("hide", "list", "zm_no_such_host")
        self.assertIn("map_remove_hide.py", r.stdout)


if __name__ == "__main__":
    unittest.main()
