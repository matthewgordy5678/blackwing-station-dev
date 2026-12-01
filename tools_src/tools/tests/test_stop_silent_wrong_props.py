"""Tests for stop_silent_wrong_props.py — synthetic data only, stdlib only.

Covers each of the four fixed paths:
  1. no _ip_machrows() rows (no GSC files / no regex match / no row near)
     -> NoMachineRowsError, never the old generic crate / drum;
  2. missing / unreadable handoff entities.json -> HandoffEntities*Error,
     never a silent {}; a file that parses but lists no boxes -> {} (true empty);
  3. no palette wall model loads -> NoPaletteWallError, never IndexError;
  4. door with no slab room and missing / empty opens -> DoorOpensMissingError
     naming the door, never IndexError.

Run:  python3 -m unittest discover -s tests -v
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stop_silent_wrong_props import (  # noqa: E402
    FALLBACK_MACHINE_MODELS, DoorOpensMissingError, HandoffEntitiesMissingError,
    HandoffEntitiesUnreadableError, LookalikeError, NoMachineRowsError,
    NoPaletteWallError, door_fill_room, find_door_opens_problems,
    handoff_door_boxes, load_machine_rows, machine_model_for,
    parse_machine_rows, require_palette_walls, require_seg_wall_kind,
    require_seg_wall_lists)

GOOD_GSC = '''\
function _ip_machrows() {
    r = [];
    r[r.size] = "perk_juggernog,0,0,100,200,0,0,juggernog_model,0";
    r[r.size] = "perk_speed,0,0,500,600,0,0,speed_model,0";
    return r;
}
'''

NO_ROWS_GSC = '''\
function something_else() {
    r = [];
    return r;
}
'''


def write_gsc(root, key, name, text):
    d = os.path.join(root, "blackwing_import_%s" % key, "scripts")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)
    return p


class TestMachineRows(unittest.TestCase):
    def test_parse_good_rows(self):
        rows, matched = parse_machine_rows(GOOD_GSC)
        self.assertTrue(matched)
        self.assertEqual(rows, [("perk_juggernog", 100.0, 200.0, "juggernog_model"),
                                ("perk_speed", 500.0, 600.0, "speed_model")])

    def test_parse_no_block(self):
        rows, matched = parse_machine_rows(NO_ROWS_GSC)
        self.assertFalse(matched)
        self.assertEqual(rows, [])

    def test_parse_skips_malformed_rows(self):
        rows, matched = parse_machine_rows(
            'function _ip_machrows() {\n r[r.size] = "short,0,0";\n'
            ' r[r.size] = "ok,0,0,1,2,0,0,good_model,0";\n return r;\n}\n')
        self.assertTrue(matched)
        self.assertEqual(rows, [("ok", 1.0, 2.0, "good_model")])

    def test_happy_path_returns_exact_row_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_gsc(tmp, "harvest", "a.gsc", GOOD_GSC)
            rows, n_files, n_matched = load_machine_rows(tmp, "harvest")
            self.assertEqual((n_files, n_matched), (1, 1))
            model = machine_model_for(rows, "perk", 105, 195, key="harvest",
                                      staging_dir=tmp, n_files=n_files, n_matched=n_matched)
            self.assertEqual(model, "juggernog_model")

    def test_no_gsc_files_raises_naming_key_and_generic(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows, n_files, n_matched = load_machine_rows(tmp, "harvest")
            self.assertEqual((rows, n_files, n_matched), ([], 0, 0))
            with self.assertRaises(NoMachineRowsError) as cm:
                machine_model_for(rows, "perk", 0, 0, key="harvest",
                                  staging_dir=tmp, n_files=n_files, n_matched=n_matched)
            msg = str(cm.exception)
            self.assertIn("harvest", msg)
            self.assertIn("perk", msg)
            self.assertIn("no staging GSC files found", msg)
            # names the generic that would have been substituted — and is not returned
            self.assertIn(FALLBACK_MACHINE_MODELS["perk"], msg)
            self.assertIsInstance(cm.exception, LookalikeError)
            self.assertNotIn("IndexError", msg)

    def test_gsc_without_machrows_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_gsc(tmp, "harvest", "a.gsc", NO_ROWS_GSC)
            rows, n_files, n_matched = load_machine_rows(tmp, "harvest")
            with self.assertRaises(NoMachineRowsError) as cm:
                machine_model_for(rows, "box", 0, 0, key="harvest",
                                  staging_dir=tmp, n_files=n_files, n_matched=n_matched)
            msg = str(cm.exception)
            self.assertIn("none contained _ip_machrows()", msg)
            self.assertIn(FALLBACK_MACHINE_MODELS["box"], msg)

    def test_rows_but_none_near_raises_naming_nearest(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_gsc(tmp, "harvest", "a.gsc", GOOD_GSC)
            rows, n_files, n_matched = load_machine_rows(tmp, "harvest")
            with self.assertRaises(NoMachineRowsError) as cm:
                machine_model_for(rows, "pap", 9000, 9000, key="harvest",
                                  staging_dir=tmp, n_files=n_files, n_matched=n_matched)
            msg = str(cm.exception)
            self.assertIn("pap", msg)
            self.assertIn("9000", msg)
            self.assertIn("nearest is", msg)
            self.assertIn("speed_model", msg)  # the nearest row's model, named
            self.assertIn(FALLBACK_MACHINE_MODELS["pap"], msg)

    def test_never_returns_a_generic_fallback(self):
        # For every kind, empty rows must raise — the old code returned the
        # generic below for exactly this input.
        for kind, generic in FALLBACK_MACHINE_MODELS.items():
            with self.subTest(kind=kind):
                with self.assertRaises(NoMachineRowsError):
                    machine_model_for([], kind, 0, 0, key="giant",
                                      staging_dir="/nonexistent", n_files=0, n_matched=0)


class TestHandoffDoorBoxes(unittest.TestCase):
    def test_missing_file_raises_naming_path_and_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "entities.json")
            with self.assertRaises(HandoffEntitiesMissingError) as cm:
                handoff_door_boxes(p, key="harvest")
            msg = str(cm.exception)
            self.assertIn(p, msg)
            self.assertIn("harvest", msg)
            self.assertIsInstance(cm.exception, LookalikeError)

    def test_malformed_json_raises_unreadable(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "entities.json")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write("{ not json")
            with self.assertRaises(HandoffEntitiesUnreadableError) as cm:
                handoff_door_boxes(p, key="mustafar")
            self.assertIn("mustafar", str(cm.exception))

    def test_happy_path_list_and_dict_forms(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "entities.json")
            data = [{"targetname": "door_a", "clip_mins": [0, 0, 0], "clip_maxs": [10, 20, 30]},
                    {"target": "door_b", "clip_mins": [1, 1, 1], "clip_maxs": [2, 2, 2]},
                    {"name": "door_c", "clip_mins": [3, 3, 3], "clip_maxs": [4, 4, 4]},
                    {"targetname": "no_clip"}]
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
            out = handoff_door_boxes(p, key="harvest")
            self.assertEqual(out, {"door_a": ([0, 0, 0], [10, 20, 30]),
                                   "door_b": ([1, 1, 1], [2, 2, 2]),
                                   "door_c": ([3, 3, 3], [4, 4, 4])})
            with open(p, "w", encoding="utf-8") as fh:
                json.dump({"entities": data}, fh)
            self.assertEqual(handoff_door_boxes(p, key="harvest"), out)

    def test_file_present_but_no_boxes_is_a_true_empty(self):
        # A file that parses but lists no clip boxes returns {} — that is
        # a true empty, not a silent one, and stays allowed.
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "entities.json")
            with open(p, "w", encoding="utf-8") as fh:
                json.dump({"entities": []}, fh)
            self.assertEqual(handoff_door_boxes(p, key="harvest"), {})


class TestPaletteWalls(unittest.TestCase):
    WALLS = {"wood": ["barn_door_01", "shed_wall_01"],
             "stone": ["concrete_wall_01"],
             "metal": ["roller_door_01"]}

    def test_empty_usable_raises_naming_palette_host_and_fix(self):
        with self.assertRaises(NoPaletteWallError) as cm:
            require_palette_walls("harvest", "zm_sat_ruby", set(), self.WALLS, "wood")
        msg = str(cm.exception)
        self.assertIn("harvest", msg)
        self.assertIn("zm_sat_ruby", msg)
        self.assertIn("bo7_candidates_zm_sat_ruby.json", msg)
        self.assertNotIn("IndexError", msg)

    def test_default_usable_returns_default(self):
        self.assertEqual(
            require_palette_walls("harvest", "zm_sat_ruby", {"wood", "stone"},
                                  self.WALLS, "wood"), "wood")

    def test_default_not_usable_returns_first_usable(self):
        self.assertEqual(
            require_palette_walls("harvest", "zm_sat_ruby", {"stone", "metal"},
                                  self.WALLS, "wood"), "metal")

    def test_empty_seg_lists_raises(self):
        with self.assertRaises(NoPaletteWallError) as cm:
            require_seg_wall_lists("mustafar", "zm_sat_hornet", {})
        self.assertIn("mustafar", str(cm.exception))
        self.assertIn("zm_sat_hornet", str(cm.exception))

    def test_nonempty_seg_lists_returns_first_kind(self):
        self.assertEqual(
            require_seg_wall_lists("mustafar", "zm_sat_hornet",
                                   {"rock": ["rock_wall"], "metal": ["door"]}), "metal")

    def test_unknown_room_kind_raises_naming_room(self):
        with self.assertRaises(NoPaletteWallError) as cm:
            require_seg_wall_kind("giant", "zm_sat_ruby", "barn", "imp_giant_lf",
                                  "fence", {"stone": ["wall"]})
        msg = str(cm.exception)
        self.assertIn("barn", msg)
        self.assertIn("fence", msg)
        self.assertIn("imp_giant_lf", msg)
        self.assertNotIn("KeyError", msg)


class TestDoorFillRoom(unittest.TestCase):
    def test_slab_room_wins(self):
        d = {"id": "door1", "marker_name": "m1", "opens": ["r2"]}
        self.assertEqual(door_fill_room(d, {"room": "r1"}), "r1")

    def test_opens_used_when_no_slab(self):
        d = {"id": "door1", "marker_name": "m1", "opens": ["r2", "r3"]}
        self.assertEqual(door_fill_room(d, None), "r2")
        self.assertEqual(door_fill_room(d, {}), "r2")

    def test_missing_opens_raises_naming_door(self):
        d = {"id": "door_new9", "marker_name": "zm_door_9"}
        with self.assertRaises(DoorOpensMissingError) as cm:
            door_fill_room(d, None)
        msg = str(cm.exception)
        self.assertIn("door_new9", msg)
        self.assertIn("zm_door_9", msg)
        self.assertNotIn("IndexError", msg)

    def test_empty_opens_raises(self):
        d = {"id": "door_new9", "marker_name": "", "opens": []}
        with self.assertRaises(DoorOpensMissingError) as cm:
            door_fill_room(d, None)
        self.assertIn("door_new9", str(cm.exception))

    def test_find_problems_scans_a_project(self):
        proj = {"walls": [{"targetname": "d1", "purpose": "door", "room": "r1"}],
                "doors": [{"id": "d1", "opens": ["r1"]},
                          {"id": "d2", "marker_name": "m2", "opens": ["r1"]},
                          {"id": "d3", "marker_name": "m3"},
                          {"id": "d4", "opens": []}]}
        problems = find_door_opens_problems(proj)
        self.assertEqual(len(problems), 2)
        self.assertIn("d3", str(problems[0]))
        self.assertIn("d4", str(problems[1]))
        self.assertTrue(all(isinstance(e, DoorOpensMissingError) for e in problems))

    def test_all_errors_share_the_base_class(self):
        for cls in (NoMachineRowsError, HandoffEntitiesMissingError,
                    HandoffEntitiesUnreadableError, NoPaletteWallError,
                    DoorOpensMissingError):
            self.assertTrue(issubclass(cls, LookalikeError))


if __name__ == "__main__":
    unittest.main()
