#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for door_debris_maker.py - stdlib unittest only.

Two layers:
  * synthetic projects built inline (every validation rule, every edit);
  * real repo data excerpts in fixtures/ - harvest_excerpt.json (the full
    rooms + doors of tools_src/data/maps/harvest.json at HEAD b4b3578, plus
    its door slab walls) and giant_debris_excerpt.json (the two
    marker_kind zombie_debris doors of imp_giant_fb.json with their rooms).
    Fixtures are project metadata (room/door rows), not game assets.
    If a fixture file is missing the real-data tests SKIP, they never fail.

Run:  py -3.12 -m unittest discover -s tests -v
      (from the door_debris_maker folder; python3 on this box)
"""
import copy
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import door_debris_maker as ddm  # noqa: E402

FIXTURES = os.path.join(HERE, "fixtures", "muse_makers")


def synth_project():
    """Start room + chapel + smokehouse, two doors, one debris pile."""
    return {
        "title": "synthetic",
        "rooms": [
            {"id": "square", "name": "Square", "zone": "start_zone",
             "bounds": {"x0": -1024, "y0": -1024, "x1": 1024, "y1": 1024,
                        "floor_z": 0, "ceiling_z": 384}},
            {"id": "chapel", "name": "Chapel", "zone": "chapel_zone",
             "bounds": {"x0": -1024, "y0": 1024, "x1": 1024, "y1": 2048,
                        "floor_z": 0, "ceiling_z": 384}},
            {"id": "smokehouse", "name": "Smokehouse", "zone": "smokehouse_zone",
             "bounds": {"x0": 1024, "y0": -1024, "x1": 2048, "y1": 1024,
                        "floor_z": 0, "ceiling_z": 384}},
        ],
        "player_spawns": [{"room": "square", "pos": [0, 0, 0]}],
        "walls": [
            {"id": "w1", "room": "square", "purpose": "door",
             "targetname": "door_chapel", "center": [0, 1024, 96],
             "half": [128, 8, 96]},
            {"id": "w2", "room": "square", "purpose": "door",
             "targetname": "door_docks", "center": [1024, 0, 96],
             "half": [8, 128, 96]},
        ],
        "doors": [
            {"id": "door_chapel", "price": 750, "zone_a": "start_zone",
             "zone_b": "chapel_zone", "opens": ["square", "chapel"],
             "flag": "enter_chapel",
             "trigger": {"center": [0, 1024, 48], "half": [128, 64, 48]}},
            {"id": "door_docks", "price": 1000, "zone_a": "start_zone",
             "zone_b": "smokehouse_zone", "opens": ["square", "smokehouse"],
             "flag": "enter_docks",
             "trigger": {"center": [1024, 0, 48], "half": [64, 128, 48]},
             "marker_kind": "zombie_debris", "why": "marker docks_debris",
             "price_from": "marker cost"},
        ],
    }


def load_fixture(name):
    path = os.path.join(FIXTURES, name)
    if not os.path.exists(path):
        raise unittest.SkipTest("fixture %s not present" % name)
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def codes(report, level="errors"):
    return {item["code"] for item in report[level]}


class TestKind(unittest.TestCase):
    def test_plain_door_is_door(self):
        self.assertEqual(ddm.kind_of(synth_project()["doors"][0]), "door")

    def test_marker_kind_debris(self):
        self.assertEqual(ddm.kind_of(synth_project()["doors"][1]), "debris")

    def test_junk_in_why_is_debris(self):
        self.assertTrue(ddm.is_debris({"why": "junk pile by the stairs"}))

    def test_debris_in_id_is_debris(self):
        self.assertTrue(ddm.is_debris({"id": "door_debris_hall"}))

    def test_price_locked_by_price_from(self):
        door = synth_project()["doors"][1]
        self.assertTrue(ddm.price_locked(door))

    def test_price_locked_handmade_no_why(self):
        self.assertTrue(ddm.price_locked({"id": "door_x"}))

    def test_price_not_locked_with_why(self):
        self.assertFalse(ddm.price_locked({"id": "door_x", "why": "auto: narrow passage"}))


class TestList(unittest.TestCase):
    def test_rows_carry_price_opens_zones(self):
        rows = ddm.list_rows(synth_project())
        self.assertEqual(len(rows), 2)
        chapel = rows[0]
        self.assertEqual(chapel["price"], 750)
        self.assertEqual(chapel["opens"], ["square", "chapel"])
        self.assertEqual(chapel["opens_zones"], ["start_zone", "chapel_zone"])
        self.assertEqual(chapel["slabs"], 1)

    def test_depth_from_start(self):
        depths = ddm.door_depths(synth_project())
        self.assertEqual(depths["door_chapel"], 1)
        self.assertEqual(depths["door_docks"], 1)

    def test_depth_two_doors_deep(self):
        proj = synth_project()
        proj["rooms"].append(
            {"id": "barn", "name": "Barn", "zone": "barn_zone",
             "bounds": {"x0": 1024, "y0": 1024, "x1": 2048, "y1": 2048,
                        "floor_z": 0, "ceiling_z": 384}})
        proj["doors"].append(
            {"id": "door_barn", "price": 1250, "zone_a": "chapel_zone",
             "zone_b": "barn_zone", "opens": ["chapel", "barn"],
             "flag": "enter_barn",
             "trigger": {"center": [1024, 1024, 48], "half": [64, 128, 48]}})
        # Without this solid wall the barn would be reachable for free from
        # the smokehouse (shared open edge y=1024), so the door would be
        # depth 1, not 2: the wall is what makes the door the only way in.
        proj["walls"].append(
            {"id": "w3", "room": "smokehouse", "purpose": "wall",
             "center": [1536, 1024, 96], "half": [512, 8, 96]})
        self.assertEqual(ddm.door_depths(proj)["door_barn"], 2)

    def test_unreachable_door_depth_none(self):
        proj = synth_project()
        proj["rooms"].append(
            {"id": "far", "name": "Far", "zone": "far_zone",
             "bounds": {"x0": 9000, "y0": 9000, "x1": 9999, "y1": 9999,
                        "floor_z": 0, "ceiling_z": 384}})
        proj["doors"].append(
            {"id": "door_far", "price": 1500, "zone_a": "far_zone",
             "zone_b": "far_zone", "opens": ["far", "far"],
             "flag": "enter_far",
             "trigger": {"center": [9500, 9500, 48], "half": [64, 64, 48]}})
        self.assertIsNone(ddm.door_depths(proj)["door_far"])

    def test_format_list_text(self):
        out = ddm.format_list(synth_project())
        self.assertIn("door_chapel", out)
        self.assertIn("debris", out)
        self.assertIn("1 doors + 1 debris = 2 rows", out)
        self.assertIn("1750 Essence", out)

    def test_format_list_kind_filter(self):
        out = ddm.format_list(synth_project(), kind="debris")
        self.assertIn("door_docks", out)
        self.assertNotIn("door_chapel", out)

    def test_depth_price_tiers(self):
        self.assertEqual(ddm.depth_price(1), 750)
        self.assertEqual(ddm.depth_price(2), 1000)
        self.assertEqual(ddm.depth_price(4), 1500)
        self.assertEqual(ddm.depth_price(9), 1500)
        self.assertEqual(ddm.depth_price(1, debris=True), 1000)
        self.assertEqual(ddm.depth_price(2, debris=True), 1250)
        self.assertEqual(ddm.depth_price(9, debris=True), 1250)


class TestValidate(unittest.TestCase):
    def test_clean_project_passes(self):
        report = ddm.validate(synth_project())
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["warnings"], [])

    def test_duplicate_id(self):
        proj = synth_project()
        proj["doors"].append(copy.deepcopy(proj["doors"][0]))
        self.assertIn("DUP_ID", codes(ddm.validate(proj)))

    def test_negative_price(self):
        proj = synth_project()
        proj["doors"][0]["price"] = -500
        self.assertIn("PRICE_NEGATIVE", codes(ddm.validate(proj)))

    def test_missing_price(self):
        proj = synth_project()
        del proj["doors"][0]["price"]
        self.assertIn("PRICE_MISSING", codes(ddm.validate(proj)))

    def test_zero_price_is_warning_not_error(self):
        proj = synth_project()
        proj["doors"][0]["price"] = 0
        report = ddm.validate(proj)
        self.assertNotIn("PRICE_ZERO", codes(report))
        self.assertIn("PRICE_ZERO", codes(report, "warnings"))

    def test_opens_too_few(self):
        proj = synth_project()
        proj["doors"][0]["opens"] = ["square"]
        self.assertIn("OPENS_TOO_FEW", codes(ddm.validate(proj)))

    def test_opens_unknown_room(self):
        proj = synth_project()
        proj["doors"][0]["opens"] = ["square", "no_such_room"]
        self.assertIn("OPENS_UNKNOWN_ROOM", codes(ddm.validate(proj)))

    def test_opens_duplicate_room(self):
        proj = synth_project()
        proj["doors"][0]["opens"] = ["square", "square"]
        self.assertIn("OPENS_DUP_ROOM", codes(ddm.validate(proj)))

    def test_zone_mismatch(self):
        # Real-data case: imp_giant_fb door_new8 zone_a 'zone_r01' vs the
        # room's zone 'zone_l0_z0'. Here: chapel row says zone_b is wrong.
        proj = synth_project()
        proj["doors"][0]["zone_b"] = "wrong_zone"
        self.assertIn("ZONE_MISMATCH", codes(ddm.validate(proj), "warnings"))

    def test_no_slab_warning(self):
        proj = synth_project()
        proj["walls"] = [w for w in proj["walls"]
                         if w.get("targetname") != "door_chapel"]
        self.assertIn("NO_SLAB", codes(ddm.validate(proj), "warnings"))

    def test_no_trigger_error(self):
        proj = synth_project()
        del proj["doors"][0]["trigger"]
        self.assertIn("NO_TRIGGER", codes(ddm.validate(proj)))

    def test_duplicate_flag(self):
        proj = synth_project()
        proj["doors"][1]["flag"] = proj["doors"][0]["flag"]
        self.assertIn("FLAG_DUP", codes(ddm.validate(proj)))

    def test_debris_price_off_tier(self):
        proj = synth_project()
        debris = proj["doors"][1]
        del debris["price_from"]          # unlock it: no longer BO3-priced
        debris["price"] = 750             # 750 is a door tier, not a debris tier
        self.assertIn("DEBRIS_PRICE_OFF_TIER", codes(ddm.validate(proj), "warnings"))

    def test_debris_price_on_tier_ok(self):
        proj = synth_project()
        debris = proj["doors"][1]
        del debris["price_from"]
        debris["price"] = 1250
        self.assertNotIn("DEBRIS_PRICE_OFF_TIER", codes(ddm.validate(proj), "warnings"))

    def test_unreachable_door_warns(self):
        proj = synth_project()
        proj["rooms"].append(
            {"id": "far", "name": "Far", "zone": "far_zone",
             "bounds": {"x0": 9000, "y0": 9000, "x1": 9999, "y1": 9999,
                        "floor_z": 0, "ceiling_z": 384}})
        proj["rooms"].append(
            {"id": "far2", "name": "Far 2", "zone": "far2_zone",
             "bounds": {"x0": 10000, "y0": 9000, "x1": 10999, "y1": 9999,
                        "floor_z": 0, "ceiling_z": 384}})
        proj["doors"].append(
            {"id": "door_far", "price": 1500, "zone_a": "far_zone",
             "zone_b": "far2_zone", "opens": ["far", "far2"],
             "flag": "enter_far",
             "trigger": {"center": [9500, 9500, 48], "half": [64, 64, 48]}})
        self.assertIn("UNREACHABLE", codes(ddm.validate(proj), "warnings"))


class TestEdits(unittest.TestCase):
    def test_set_price(self):
        proj = synth_project()
        old = ddm.set_price(proj, "door_chapel", 1250)
        self.assertEqual(old, 750)
        self.assertEqual(proj["doors"][0]["price"], 1250)

    def test_set_price_rejects_negative(self):
        with self.assertRaises(ddm.MakerError):
            ddm.set_price(synth_project(), "door_chapel", -1)

    def test_set_price_rejects_unknown_door(self):
        with self.assertRaises(ddm.MakerError):
            ddm.set_price(synth_project(), "nope", 1000)

    def test_set_opens_refreshes_zones(self):
        proj = synth_project()
        old = ddm.set_opens(proj, "door_chapel", "chapel", "smokehouse")
        self.assertEqual(old, ["square", "chapel"])
        door = proj["doors"][0]
        self.assertEqual(door["opens"], ["chapel", "smokehouse"])
        self.assertEqual(door["zone_a"], "chapel_zone")
        self.assertEqual(door["zone_b"], "smokehouse_zone")

    def test_set_opens_rejects_same_room_twice(self):
        with self.assertRaises(ddm.MakerError):
            ddm.set_opens(synth_project(), "door_chapel", "square", "square")

    def test_set_opens_rejects_unknown_room(self):
        with self.assertRaises(ddm.MakerError):
            ddm.set_opens(synth_project(), "door_chapel", "square", "nowhere")

    def test_add_door_creates_row_and_slab(self):
        proj = synth_project()
        door, wall = ddm.add_door(proj, 0, -1024, along="x", width=256,
                                  price=1000, opens=("square", "smokehouse"))
        self.assertEqual(door["price"], 1000)
        self.assertEqual(door["opens"], ["square", "smokehouse"])
        self.assertEqual(door["zone_a"], "start_zone")
        self.assertEqual(door["zone_b"], "smokehouse_zone")
        self.assertEqual(door["flag"], "enter_" + door["id"])
        self.assertEqual(wall["purpose"], "door")
        self.assertEqual(wall["targetname"], door["id"])
        self.assertEqual(ddm.validate(proj)["errors"], [])

    def test_add_debris_marks_marker_kind(self):
        proj = synth_project()
        door, _wall = ddm.add_door(proj, 0, -1024, kind="debris",
                                   opens=("square", "smokehouse"))
        self.assertEqual(door["marker_kind"], "zombie_debris")
        self.assertEqual(ddm.kind_of(door), "debris")

    def test_add_rejects_duplicate_id(self):
        with self.assertRaises(ddm.MakerError):
            ddm.add_door(synth_project(), 0, 0, door_id="door_chapel")

    def test_add_rejects_bad_width(self):
        with self.assertRaises(ddm.MakerError):
            ddm.add_door(synth_project(), 0, 0, width=32)

    def test_remove_door_and_slabs(self):
        proj = synth_project()
        n = ddm.remove_door(proj, "door_chapel")
        self.assertEqual(n, 1)
        self.assertEqual([d["id"] for d in proj["doors"]], ["door_docks"])
        self.assertEqual([w.get("targetname") for w in proj["walls"]],
                         ["door_docks"])

    def test_remove_unknown_door(self):
        with self.assertRaises(ddm.MakerError):
            ddm.remove_door(synth_project(), "nope")

    def test_reprice_skips_locked_and_keeps_tiers(self):
        proj = synth_project()
        proj["doors"][0]["price"] = 1500   # depth 1 -> should become 750
        proj["doors"][0]["why"] = "auto: narrow passage"  # unlocked
        plan = ddm.reprice_plan(proj)
        self.assertEqual(plan, {"door_chapel": (1500, 750)})
        # door_docks is price-locked (price_from) so it is never repriced,
        # even though 1000 is not its depth-1 debris tier... it IS 1000,
        # the depth-1 debris tier, so it would not change anyway.

    def test_reprice_debris_tier(self):
        proj = synth_project()
        debris = proj["doors"][1]
        del debris["price_from"]
        debris["why"] = "auto: narrow passage"
        debris["price"] = 750
        plan = ddm.reprice_plan(proj)
        self.assertEqual(plan, {"door_docks": (750, 1000)})

    def test_save_copy_never_overwrites_source(self):
        import tempfile
        proj = synth_project()
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "map.json")
            with open(src, "w", encoding="utf-8") as fh:
                json.dump(proj, fh)
            with self.assertRaises(ddm.MakerError):
                ddm.save_copy(proj, src, out=src)
            out = ddm.save_copy(proj, src)
            self.assertTrue(out.endswith("_ddm.json"))
            self.assertTrue(os.path.exists(out))
            with open(src, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["doors"][0]["price"], 750)


class TestMarkerFile(unittest.TestCase):
    def test_marker_file_refused(self):
        import tempfile
        marker = {"rooms": [], "doors": [
            {"name": "door_ahch_to_hut", "flag": "enter_ahch_to_hut",
             "pos": [-8840.0, 9600.0, 0.0], "along": "y", "width": 256.0,
             "cost": 1250, "zones": ["a_zone", "b_zone"], "slabs": 1}]}
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "markers.json")
            with open(src, "w", encoding="utf-8") as fh:
                json.dump(marker, fh)
            with self.assertRaises(ddm.MakerError) as ctx:
                ddm.load_project(src)
            self.assertIn("MARKER", str(ctx.exception))


class TestCLI(unittest.TestCase):
    def _run(self, argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = ddm.main(argv)
        return code, buf.getvalue()

    def test_cli_list(self):
        import tempfile
        proj = synth_project()
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "map.json")
            with open(src, "w", encoding="utf-8") as fh:
                json.dump(proj, fh)
            code, out = self._run(["list", src])
            self.assertEqual(code, 0)
            self.assertIn("door_chapel", out)
            self.assertIn("debris", out)

    def test_cli_validate_clean_is_zero(self):
        import tempfile
        proj = synth_project()
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "map.json")
            with open(src, "w", encoding="utf-8") as fh:
                json.dump(proj, fh)
            code, out = self._run(["validate", src])
            self.assertEqual(code, 0)
            self.assertIn("0 errors, 0 warnings", out)

    def test_cli_validate_dirty_is_one(self):
        import tempfile
        proj = synth_project()
        proj["doors"][0]["opens"] = ["square"]
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "map.json")
            with open(src, "w", encoding="utf-8") as fh:
                json.dump(proj, fh)
            code, out = self._run(["validate", src])
            self.assertEqual(code, 1)
            self.assertIn("OPENS_TOO_FEW", out)

    def test_cli_set_price_writes_copy_not_source(self):
        import tempfile
        proj = synth_project()
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "map.json")
            with open(src, "w", encoding="utf-8") as fh:
                json.dump(proj, fh)
            code, out = self._run(["set-price", src, "door_chapel", "1250"])
            self.assertEqual(code, 0)
            with open(src, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["doors"][0]["price"], 750)
            copy_path = os.path.join(tmp, "map_ddm.json")
            with open(copy_path, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["doors"][0]["price"], 1250)


class TestRealData(unittest.TestCase):
    def test_harvest_excerpt_nine_doors(self):
        proj = load_fixture("harvest_excerpt.json")
        rows = ddm.list_rows(proj)
        self.assertEqual(len(rows), 9)
        self.assertEqual({r["kind"] for r in rows}, {"door"})
        self.assertEqual(sorted({r["price"] for r in rows}),
                         [750, 1000, 1250, 1500])
        self.assertTrue(all(len(r["opens"]) == 2 for r in rows))
        self.assertTrue(all(r["slabs"] >= 1 for r in rows))

    def test_harvest_excerpt_validates_clean(self):
        proj = load_fixture("harvest_excerpt.json")
        report = ddm.validate(proj)
        self.assertEqual(report["errors"], [], report)
        self.assertEqual(report["warnings"], [], report)

    def test_harvest_list_total(self):
        proj = load_fixture("harvest_excerpt.json")
        out = ddm.format_list(proj)
        self.assertIn("9 doors + 0 debris = 9 rows", out)
        self.assertIn("door_smokehouse", out)

    def test_giant_debris_excerpt(self):
        proj = load_fixture("giant_debris_excerpt.json")
        rows = ddm.list_rows(proj)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["kind"] == "debris" for r in rows))
        self.assertEqual({r["id"] for r in rows}, {"door_new8", "door_new9"})
        self.assertTrue(all(r["price"] == 1000 for r in rows))
        self.assertTrue(all(r["locked"] for r in rows))  # price_from: marker cost

    def test_giant_debris_zone_mismatch_is_real(self):
        # door_new8 says zone_a 'zone_r01' but room r01's zone is 'zone_l0_z0'
        # (real drift in the repo data, not a test invention).
        proj = load_fixture("giant_debris_excerpt.json")
        report = ddm.validate(proj)
        mismatch = [w for w in report["warnings"] if w["code"] == "ZONE_MISMATCH"]
        self.assertTrue(mismatch, report)
        self.assertEqual(report["errors"], [], report)


if __name__ == "__main__":
    unittest.main(verbosity=2)
