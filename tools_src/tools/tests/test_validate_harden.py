"""Tests for validate_harden.py - synthetic projects + malformed variants.

Run:  python3 test_validate_harden.py [-v]
Real-core tests (against the actual map_maker_core.py) run when the module
is importable: set MAP_MAKER_CORE_DIR to the folder holding
map_maker_core.py (e.g. a read-only fetch of the public dev repo), or put
that folder on PYTHONPATH. Otherwise those tests SKIP (never fail) and the
fake-function tests still prove the hardening logic.

Rule: counts are printed, never faked - the summary at the end is the
unittest result (tests run / failures / errors / skips).
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import validate_harden as VH  # noqa: E402

CORE_DIR = os.environ.get("MAP_MAKER_CORE_DIR", "") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if CORE_DIR and CORE_DIR not in sys.path:
    sys.path.insert(0, CORE_DIR)
try:
    import map_maker_core as M  # noqa: E402
    HAS_CORE = True
except Exception:  # noqa: BLE001
    M = None
    HAS_CORE = False


def base_proj():
    return {
        "map": "test", "title": "Test", "bo7map": "zm_test", "builder": "drawn",
        "budget": {"cap": 820, "base": 500, "visible": 0},
        "anchor_bo7": [0, 0, 0], "anchor_bo3": [100, 100, 0], "yaw": 0,
        "rooms": [{"id": "r1", "name": "Start",
                   "bounds": {"x0": 0, "y0": 0, "x1": 512, "y1": 512, "floor_z": 0}},
                  {"id": "r2", "name": "Second",
                   "bounds": {"x0": 512, "y0": 0, "x1": 1024, "y1": 512, "floor_z": 0}}],
        "walls": [],
        "doors": [{"id": "d1", "price": 750, "opens": ["r1", "r2"],
                   "zone_a": "r1", "zone_b": "r2"},
                  {"id": "d2", "price": 1000, "opens": ["r1", "r2"],
                   "zone_a": "r1", "zone_b": "r2"}],
        "buys": [], "perks": [], "props": [], "pads": [],
        "zombie_spawns": [{"id": "z1", "pos": [100, 100, 0], "room": "r1"},
                          {"id": "z2", "pos": [600, 100, 0], "room": "r2"}],
        "player_spawns": [{"id": "p1", "pos": [120, 120, 0], "room": "r1"}],
    }


def minimal_plan(proj):
    """A plan with no tiles: enough for run_checks' rects/reachability, no files needed."""
    return {"rooms": [{"room": r["id"], "tiles": [], "stats": {"doorways_blocked": []}}
                    for r in proj["rooms"] if isinstance(r, dict) and r.get("id")],
            "total_tiles": 0, "map_maker": {}}


def good_res():
    return {"lines": [("ok", "Entities: 264 free per room (cap 820 - map 500 - visible 0)")],
            "room_tiles": {"r1": 10, "r2": 5}, "free": 264, "room_cap": 264,
            "reach": {}, "nav": {}, "total_tiles": 15, "fit": None}


def canvas_light_old(n, free):
    """The old pyw canvas rule (L5409): BAD if n > free."""
    return "red" if n > free else "grey"


def canvas_light_new(n, free):
    """The patched pyw canvas rule: free=None means unknown, never red."""
    if free is None:
        return "grey"
    return "red" if n > free else "grey"


class TestSections(unittest.TestCase):
    def test_budget_missing(self):
        p = base_proj()
        del p["budget"]
        lines, free = VH.budget_section(p)
        self.assertIsNone(free)
        self.assertEqual([lv for lv, _ in lines], ["bad"])
        self.assertIn("budget", lines[0][1])

    def test_budget_non_numeric_cap(self):
        p = base_proj()
        p["budget"]["cap"] = "lots"
        lines, free = VH.budget_section(p)
        self.assertIsNone(free)
        self.assertEqual(len(lines), 1)
        self.assertIn("cap", lines[0][1])

    def test_budget_good(self):
        lines, free = VH.budget_section(base_proj())
        self.assertEqual(free, 320)
        self.assertEqual(lines[0][0], "ok")

    def test_door_bad_price_is_one_named_row(self):
        p = base_proj()
        p["doors"][0]["price"] = "abc"
        lines = VH.doors_section(p, slabs={})
        bad = [t for lv, t in lines if lv == "bad"]
        self.assertEqual(len(bad), 1)
        self.assertIn("d1", bad[0])
        self.assertIn("abc", bad[0])
        # the good door still produces its own checks (no warn about d2's price)
        self.assertNotIn("d2", " ".join(t for lv, t in lines if lv == "bad"))

    def test_door_missing_id_is_one_named_row(self):
        p = base_proj()
        del p["doors"][1]["id"]
        lines = VH.doors_section(p, slabs={})
        bad = [t for lv, t in lines if lv == "bad"]
        self.assertEqual(len(bad), 1)
        self.assertIn("#1", bad[0])

    def test_spawn_missing_pos_is_one_named_row(self):
        p = base_proj()
        del p["zombie_spawns"][0]["pos"]
        lines = VH.spawns_section(p)
        bad = [t for lv, t in lines if lv == "bad"]
        self.assertEqual(len(bad), 1)
        self.assertIn("z1", bad[0])
        # the other spawns are still counted in the summary line
        summary = [t for lv, t in lines if t.startswith("Spawns:")]
        self.assertEqual(len(summary), 1)
        self.assertIn("2 zombie, 1 player", summary[0])

    def test_room_missing_id_and_bounds(self):
        p = base_proj()
        del p["rooms"][1]["id"]
        p["rooms"][0].pop("bounds")
        lines = VH.rooms_section(p)
        bad = [t for lv, t in lines if lv == "bad"]
        self.assertEqual(len(bad), 2)
        self.assertTrue(any("#1" in t for t in bad))
        self.assertTrue(any("r1" in t and "bounds" in t for t in bad))

    def test_navmesh_no_reader_skips_cleanly(self):
        lines = VH.navmesh_section(base_proj(), host_background_fn=None)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0][0], "warn")
        self.assertIn("skipped", lines[0][1])


class TestRunChecksSafe(unittest.TestCase):
    def test_fake_run_checks_failure_falls_back_with_named_rows(self):
        p = base_proj()
        p["doors"][0]["price"] = "abc"

        def boom(proj, plan=None, catfull=None):
            raise ValueError("invalid literal for int() with base 10: 'abc'")

        res = VH.run_checks_safe(p, plan=minimal_plan(p), run_checks_fn=boom)
        # budget itself is fine in this project, so free is the real budget
        self.assertEqual(res["free"], 320)
        bad = [t for lv, t in res["lines"] if lv == "bad"]
        self.assertEqual(len(bad), 1)
        self.assertIn("d1", bad[0])
        self.assertTrue(res.get("safe_mode"))

    def test_fake_run_checks_missing_budget_free_is_none(self):
        p = base_proj()
        del p["budget"]

        def boom(proj, plan=None, catfull=None):
            raise KeyError("budget")

        res = VH.run_checks_safe(p, plan=minimal_plan(p), run_checks_fn=boom)
        self.assertIsNone(res["free"])
        bad = [t for lv, t in res["lines"] if lv == "bad"]
        self.assertTrue(any("budget" in t for t in bad))
        # spawns still checked: the summary line is present
        self.assertTrue(any(t.startswith("Spawns:") for _lv, t in res["lines"]))

    def test_safe_res_keeps_last_good(self):
        out = VH.safe_res(good_res(), ValueError("boom"))
        self.assertEqual(out["free"], 264)
        self.assertEqual(out["room_tiles"], {"r1": 10, "r2": 5})
        self.assertTrue(out.get("stale"))
        self.assertTrue(any("last good" in t for _lv, t in out["lines"]))

    def test_safe_res_no_good_res_free_is_none(self):
        out = VH.safe_res(None, KeyError("budget"))
        self.assertIsNone(out["free"])
        self.assertIsNone(out["room_cap"])
        self.assertTrue(out.get("stale"))
        self.assertTrue(any("checks unavailable" in t for _lv, t in out["lines"]))

    def test_safe_res_rejects_poisoned_fake_res(self):
        poisoned = {"lines": [("bad", "check failed: boom")], "room_tiles": {}, "free": 0}
        out = VH.safe_res(poisoned, ValueError("boom"))
        self.assertIsNone(out["free"])

    def test_old_cascade_red_new_rule_not_red(self):
        # Old _recheck fake res: free=0, room r1 has 10 tiles -> canvas BAD.
        self.assertEqual(canvas_light_old(10, 0), "red")
        # New safe_res with no good res: free=None -> canvas must NOT go red.
        out = VH.safe_res(None, ValueError("boom"))
        self.assertEqual(canvas_light_new(10, out["free"]), "grey")
        # And keeping the last good res also stays non-red.
        kept = VH.safe_res(good_res(), ValueError("boom"))
        self.assertEqual(canvas_light_new(10, kept["free"]), "grey")


@unittest.skipUnless(HAS_CORE, "map_maker_core not importable (set MAP_MAKER_CORE_DIR)")
class TestRealCore(unittest.TestCase):
    @unittest.skip("Claude merge 12-01: proved the PRISTINE core raised; the merged core no longer does")
    def test_real_run_checks_raises_on_each_malformed_variant(self):
        variants = {
            "missing budget": lambda p: p.pop("budget"),
            "bad door price": lambda p: p["doors"][0].update(price="abc"),
            "spawn missing pos": lambda p: p["zombie_spawns"][0].pop("pos"),
            "room missing bounds": lambda p: p["rooms"][1].pop("bounds"),
        }
        seen = {}
        for name, mut in variants.items():
            p = base_proj()
            mut(p)
            with self.assertRaises(Exception, msg=name):
                M.run_checks(p, minimal_plan(p), {})
            seen[name] = True
        self.assertEqual(len(seen), 4)

    def test_real_run_checks_safe_each_variant(self):
        variants = {
            "missing budget": (lambda p: p.pop("budget"), "budget"),
            "bad door price": (lambda p: p["doors"][0].update(price="abc"), "d1"),
            "spawn missing pos": (lambda p: p["zombie_spawns"][0].pop("pos"), "z1"),
            "room missing bounds": (lambda p: p["rooms"][1].pop("bounds"), "r2"),
        }
        for name, (mut, needle) in variants.items():
            p = base_proj()
            mut(p)
            res = VH.run_checks_safe(p, plan=minimal_plan(p))
            bad = [t for lv, t in res["lines"] if lv == "bad"]
            self.assertEqual(len(bad), 1, "%s: bad rows = %r" % (name, bad))
            self.assertIn(needle, bad[0], name)
            # every other section still produced its rows
            self.assertTrue(any(t.startswith("Spawns:") for _lv, t in res["lines"]), name)

    def test_real_run_checks_clean_matches(self):
        p = base_proj()
        real = M.run_checks(p, minimal_plan(p), {})
        safe = VH.run_checks_safe(p, plan=minimal_plan(p))
        self.assertEqual(safe["lines"], real["lines"])
        self.assertEqual(safe["free"], real["free"])

    @unittest.skip("Claude merge 12-01: proved the PRISTINE core raised; the merged core no longer does")
    def test_real_validate_room_missing_id(self):
        p = base_proj()
        del p["rooms"][1]["id"]
        with self.assertRaises(KeyError):
            M.validate(p, {}, {})
        rows = VH.validate_safe(p, res={}, mm={})
        malformed = [r for r in rows if r.get("kind") == "malformed"]
        self.assertEqual(len(malformed), 1)
        self.assertIn("#1", malformed[0]["text"])
        # the rest of validation still ran: more rows than just the malformed one
        self.assertGreater(len(rows), 1)
        self.assertFalse(any("validation failed" in r["text"] for r in rows))

    @unittest.skip("Claude merge 12-01: proved the PRISTINE core raised; the merged core no longer does")
    def test_real_validate_door_missing_id_unknown_room(self):
        p = base_proj()
        del p["doors"][0]["id"]
        p["doors"][0]["opens"] = ["r1", "nope"]
        with self.assertRaises(KeyError):
            M.validate(p, {}, {})
        rows = VH.validate_safe(p, res={}, mm={})
        malformed = [r for r in rows if r.get("kind") == "malformed"]
        self.assertEqual(len(malformed), 1)
        self.assertIn("doors", malformed[0]["text"])
        self.assertGreater(len(rows), 1)

    @unittest.skip("Claude merge 12-01: proved the PRISTINE core raised; the merged core no longer does")
    def test_real_validate_player_spawn_missing_pos(self):
        p = base_proj()
        del p["player_spawns"][0]["pos"]
        with self.assertRaises(Exception):
            M.validate(p, {}, {})
        rows = VH.validate_safe(p, res={}, mm={})
        malformed = [r for r in rows if r.get("kind") == "malformed"]
        self.assertEqual(len(malformed), 1)
        self.assertIn("p1", malformed[0]["text"])
        self.assertGreater(len(rows), 1)

    def test_real_validate_clean_matches(self):
        p = base_proj()
        real = M.validate(p, {}, {})
        safe = VH.validate_safe(p, res={}, mm={})
        self.assertEqual(len(safe), len(real))
        self.assertEqual([r["text"] for r in safe], [r["text"] for r in real])

    def test_real_validate_two_bad_objects(self):
        p = base_proj()
        del p["rooms"][1]["id"]
        del p["player_spawns"][0]["pos"]
        rows = VH.validate_safe(p, res={}, mm={})
        malformed = [r for r in rows if r.get("kind") == "malformed"]
        self.assertEqual(len(malformed), 2)
        self.assertGreater(len(rows), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
