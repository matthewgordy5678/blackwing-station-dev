"""Tests for the PATCHED map_maker_core.py (after make_patches.py applies
the patches) - the malformed variants that used to raise must now return
rows, with exactly one named bad row each and the rest still present.

Run:  MAP_MAKER_CORE_DIR=<dir with patched map_maker_core.py>
      python3 test_patched_core.py [-v]
The dir also needs bo3_room_to_bo7_geo.py + bw_paths.py beside the core
(the core imports them), exactly like the real tools/ folder.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_validate_harden import base_proj, minimal_plan  # noqa: E402

CORE_DIR = os.environ.get("MAP_MAKER_CORE_DIR", "") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if CORE_DIR and CORE_DIR not in sys.path:
    sys.path.insert(0, CORE_DIR)
import map_maker_core as M  # noqa: E402


class TestPatchedCore(unittest.TestCase):
    def test_run_checks_each_variant_returns_one_named_bad_row(self):
        variants = {
            "missing budget": (lambda p: p.pop("budget"), "budget", None),
            "bad door price": (lambda p: p["doors"][0].update(price="abc"), "d1", 320),
            "spawn missing pos": (lambda p: p["zombie_spawns"][0].pop("pos"), "z1", 320),
            "room missing bounds": (lambda p: p["rooms"][1].pop("bounds"), "r2", 320),
        }
        for name, (mut, needle, free) in variants.items():
            p = base_proj()
            mut(p)
            res = M.run_checks(p, minimal_plan(p), {})  # must NOT raise
            bad = [t for lv, t in res["lines"] if lv == "bad"]
            self.assertEqual(len(bad), 1, "%s: bad rows = %r" % (name, bad))
            self.assertIn(needle, bad[0], name)
            # Claude merge 12-01: on the PC map_import is importable, so free is the loader's real room_free
            # (not Muse's 320 from cap - base); only None vs a number matters here
            if free is None:
                self.assertIsNone(res["free"], name)
            else:
                self.assertIsInstance(res["free"], (int, float), name)
            self.assertTrue(any(t.startswith("Spawns:") for _lv, t in res["lines"]), name)

    def test_run_checks_clean_unchanged(self):
        res = M.run_checks(base_proj(), minimal_plan(base_proj()), {})
        self.assertIsInstance(res["free"], (int, float))
        self.assertTrue(any(("Entities: %d free" % res["free"]) in t for _lv, t in res["lines"]))
        self.assertFalse(any("malformed" in t or "check failed" in t
                             for _lv, t in res["lines"]))

    def test_validate_room_missing_id(self):
        p = base_proj()
        del p["rooms"][1]["id"]
        rows = M.validate(p, {}, {})  # must NOT raise
        malformed = [r for r in rows if r.get("kind") == "malformed"]
        self.assertEqual(len(malformed), 1)
        self.assertIn("#1", malformed[0]["text"])
        self.assertGreater(len(rows), 1)

    def test_validate_door_missing_id_unknown_room(self):
        p = base_proj()
        del p["doors"][0]["id"]
        p["doors"][0]["opens"] = ["r1", "nope"]
        rows = M.validate(p, {}, {})  # must NOT raise
        malformed = [r for r in rows if "is malformed" in r["text"]]
        self.assertEqual(len(malformed), 1)
        self.assertGreater(len(rows), 1)

    def test_validate_player_spawn_missing_pos(self):
        p = base_proj()
        del p["player_spawns"][0]["pos"]
        rows = M.validate(p, {}, {})  # must NOT raise
        malformed = [r for r in rows if r.get("kind") == "malformed"]
        self.assertEqual(len(malformed), 1)
        self.assertIn("p1", malformed[0]["text"])
        self.assertGreater(len(rows), 1)

    def test_validate_clean_no_malformed_rows(self):
        rows = M.validate(base_proj(), {}, {})
        self.assertFalse(any(r.get("kind") == "malformed" for r in rows))
        self.assertGreater(len(rows), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
