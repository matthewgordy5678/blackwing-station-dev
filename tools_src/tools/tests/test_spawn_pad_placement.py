"""Tests for spawn_pad_placement.py -- synthetic projects only, stdlib unittest.

Run:  python3 -m unittest test_spawn_pad_placement -v
from this folder. No repo files, no game, no network.
"""

import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import spawn_pad_placement as SPP  # noqa: E402


def room(rid, x0, y0, x1, y1, floor_z=0.0):
    return {"id": rid, "name": rid,
            "bounds": {"x0": x0, "y0": y0, "x1": x1, "y1": y1, "floor_z": floor_z}}


def wall(wid, cx, cy, hx=100.0, hy=20.0, room_id="room_a"):
    # a wall box centred (cx, cy), band floor..floor+256, like the core's
    return {"id": wid, "room": room_id, "purpose": "wall",
            "center": [cx, cy, 128.0], "half": [hx, hy, 128.0],
            "yaw": 0.0, "band": [0.0, 256.0], "src": "bo3", "kind": ""}


def base_project():
    """Two rooms (A: 0..1000, B: 1200..2200), one wall box in A at (500, 500),
    one clean zombie spawn + one clean player spawn in A, one clean pad A->B."""
    return {
        "map": "test", "rooms": [room("room_a", 0, 0, 1000, 1000),
                                 room("room_b", 1200, 0, 2200, 1000)],
        "walls": [wall("w1", 500, 500)],
        "doors": [],
        "zombie_spawns": [{"id": "zs1", "pos": [200, 200, 0], "room": "room_a"}],
        "player_spawns": [{"id": "ps1", "pos": [300, 300, 0], "room": "room_a"}],
        "pads": [{"id": "pad1", "a": [200, 800, 0], "b": [1400, 200, 0],
                  "level_a": 0, "level_b": 0, "why": "stairs (drawn)"}],
    }


def rows_of_kind(rows, kind):
    return [r for r in rows if r["kind"] == kind]


class TestPlacementRows(unittest.TestCase):
    def test_clean_project_has_zero_rows(self):
        self.assertEqual(SPP.placement_rows(base_project()), [])

    def test_zombie_spawn_in_wrong_room(self):
        p = base_project()
        p["zombie_spawns"][0]["pos"] = [1400, 200, 0]  # stands in B, names A
        rows = SPP.placement_rows(p)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["level"], r["kind"]), ("warn", "spawn room"))
        self.assertEqual((r["layer"], r["id"]), ("zombie_spawns", "zs1"))
        self.assertEqual(r["fix"], "spawn_room:zombie_spawns:zs1")
        self.assertIn("room_b", r["text"])

    def test_zombie_spawn_with_no_room_named(self):
        p = base_project()
        del p["zombie_spawns"][0]["room"]
        rows = SPP.placement_rows(p)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["kind"], "spawn room")
        self.assertEqual(rows[0]["fix"], "spawn_room:zombie_spawns:zs1")

    def test_zombie_spawn_outside_every_room(self):
        p = base_project()
        p["zombie_spawns"][0]["pos"] = [5000, 5000, 0]
        rows = SPP.placement_rows(p)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["level"], r["kind"]), ("bad", "spawn outside"))
        self.assertEqual(r["fix"], "spawn_to_room:zombie_spawns:zs1")
        # outside: no extra "in wall" row for the same spawn
        self.assertEqual(rows_of_kind(rows, "spawn in wall"), [])

    def test_player_spawn_outside_every_room(self):
        p = base_project()
        p["player_spawns"][0]["pos"] = [5000, 5000, 0]
        rows = SPP.placement_rows(p)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["level"], r["kind"]), ("bad", "spawn outside"))
        self.assertEqual((r["layer"], r["id"]), ("player_spawns", "ps1"))
        self.assertEqual(r["fix"], "spawn_to_room:player_spawns:ps1")

    def test_spawn_inside_wall_tile(self):
        p = base_project()
        p["zombie_spawns"][0]["pos"] = [500, 500, 0]  # wall box centre
        rows = SPP.placement_rows(p)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["level"], r["kind"]), ("warn", "spawn in wall"))
        self.assertEqual(r["fix"], "spawn_off_wall:zombie_spawns:zs1")

    def test_spawn_next_to_wall_is_clean(self):
        p = base_project()
        p["zombie_spawns"][0]["pos"] = [500, 600, 0]  # 80 clear of the wall box
        self.assertEqual(SPP.placement_rows(p), [])

    def test_door_slab_does_not_count_as_wall(self):
        p = base_project()
        p["walls"].append({"id": "door1", "room": "room_a", "purpose": "door",
                           "center": [200, 200, 128.0], "half": [100, 20, 128.0],
                           "yaw": 0.0, "band": [0.0, 256.0]})
        p["zombie_spawns"][0]["pos"] = [200, 200, 0]  # stands in the door slab
        self.assertEqual(SPP.placement_rows(p), [])

    def test_pad_end_outside_every_room(self):
        p = base_project()
        p["pads"][0]["b"] = [5000, 5000, 0]
        rows = SPP.placement_rows(p)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["level"], r["kind"]), ("bad", "pad end"))
        self.assertEqual((r["layer"], r["id"]), ("pads", "pad1"))
        self.assertEqual(r["fix"], "pad_to_room:pad1:b")

    def test_pad_both_ends_same_room(self):
        p = base_project()
        p["pads"][0]["b"] = [800, 800, 0]  # both ends in room A
        rows = SPP.placement_rows(p)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["level"], r["kind"]), ("warn", "pad same room"))
        self.assertIsNone(r["fix"])  # human choice: which end moves, and where

    def test_pad_end_inside_wall_tile(self):
        p = base_project()
        p["pads"][0]["b"] = [1400, 200, 0]
        p["walls"].append(wall("w2", 1400, 200, room_id="room_b"))
        rows = SPP.placement_rows(p)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["level"], r["kind"]), ("warn", "pad in wall"))
        self.assertEqual(r["fix"], "pad_off_wall:pad1:b")

    def test_pad_missing_end(self):
        p = base_project()
        del p["pads"][0]["b"]
        rows = SPP.placement_rows(p)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["level"], r["kind"]), ("bad", "pad missing end"))
        self.assertIsNone(r["fix"])
        # and a pad missing BOTH ends is still exactly one row
        del p["pads"][0]["a"]
        rows = SPP.placement_rows(p)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["kind"], "pad missing end")

    def test_rows_carry_validate_shape(self):
        p = base_project()
        p["zombie_spawns"][0]["pos"] = [1400, 200, 0]
        p["pads"][0]["b"] = [5000, 5000, 0]
        for r in SPP.placement_rows(p):
            self.assertEqual(set(r), {"level", "kind", "text", "layer", "id", "fix"})
            self.assertIn(r["level"], ("bad", "warn", "info", "ok"))

    def test_tile_rects_path_matches_wall_box_path(self):
        # rects in _tile_rects format: (cx, cy, ex, ey, zlo, zhi, is_door, room)
        p = base_project()
        p["zombie_spawns"][0]["pos"] = [500, 500, 0]
        rects = [(500, 500, 100, 20, 0, 256, False, "room_a")]
        rows = SPP.placement_rows(p, rects=rects)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["kind"], "spawn in wall")

    def test_spawn_with_no_pos_is_skipped(self):
        p = base_project()
        del p["zombie_spawns"][0]["pos"]
        self.assertEqual(SPP.placement_rows(p), [])

    def test_input_project_is_not_mutated_by_rows(self):
        p = base_project()
        before = copy.deepcopy(p)
        SPP.placement_rows(p)
        self.assertEqual(p, before)


class TestPlacementFixes(unittest.TestCase):
    def test_fix_reassigns_wrong_room_spawn(self):
        p = base_project()
        p["zombie_spawns"][0]["pos"] = [1400, 200, 0]
        before = copy.deepcopy(p)
        fixed, note = SPP.apply_placement_fix(p, "spawn_room:zombie_spawns:zs1")
        self.assertEqual(fixed["zombie_spawns"][0]["room"], "room_b")
        self.assertEqual(fixed["zombie_spawns"][0]["pos"], [1400, 200, 0])
        self.assertEqual(p, before)  # original untouched
        self.assertIn("room_b", note)
        self.assertEqual(SPP.placement_rows(fixed), [])

    def test_fix_moves_outside_zombie_spawn_into_named_room(self):
        p = base_project()
        p["zombie_spawns"][0]["pos"] = [5000, 5000, 0]
        before = copy.deepcopy(p)
        fixed, note = SPP.apply_placement_fix(p, "spawn_to_room:zombie_spawns:zs1")
        x, y, z = fixed["zombie_spawns"][0]["pos"]
        self.assertEqual(SPP.room_at(fixed["rooms"], x, y), "room_a")
        self.assertEqual(fixed["zombie_spawns"][0]["room"], "room_a")
        self.assertEqual(p, before)
        self.assertEqual(SPP.placement_rows(fixed), [])

    def test_fix_moves_outside_player_spawn_into_nearest_room(self):
        p = base_project()
        p["player_spawns"][0]["room"] = "room_nope"  # named room does not exist
        p["player_spawns"][0]["pos"] = [5000, 5000, 0]
        fixed, _note = SPP.apply_placement_fix(p, "spawn_to_room:player_spawns:ps1")
        x, y, _z = fixed["player_spawns"][0]["pos"]
        # nearest room to (5000, 5000) is room B (1200..2200)
        self.assertEqual(SPP.room_at(fixed["rooms"], x, y), "room_b")
        self.assertEqual(fixed["player_spawns"][0]["room"], "room_b")
        self.assertEqual(SPP.placement_rows(fixed), [])

    def test_fix_moves_spawn_off_wall(self):
        p = base_project()
        p["zombie_spawns"][0]["pos"] = [500, 500, 0]
        before = copy.deepcopy(p)
        fixed, note = SPP.apply_placement_fix(p, "spawn_off_wall:zombie_spawns:zs1")
        x, y, _z = fixed["zombie_spawns"][0]["pos"]
        self.assertEqual(SPP.room_at(fixed["rooms"], x, y), "room_a")
        self.assertEqual(SPP.placement_rows(fixed), [])
        self.assertEqual(p, before)
        self.assertIn("room_a", note)

    def test_fix_moves_pad_end_into_nearest_room(self):
        p = base_project()
        p["pads"][0]["b"] = [5000, 5000, 0]
        before = copy.deepcopy(p)
        fixed, _note = SPP.apply_placement_fix(p, "pad_to_room:pad1:b")
        x, y, _z = fixed["pads"][0]["b"]
        self.assertEqual(SPP.room_at(fixed["rooms"], x, y), "room_b")
        self.assertEqual(SPP.placement_rows(fixed), [])
        self.assertEqual(p, before)

    def test_fix_moves_pad_end_off_wall(self):
        p = base_project()
        p["walls"].append(wall("w2", 1400, 200, room_id="room_b"))
        p["pads"][0]["b"] = [1400, 200, 0]
        fixed, _note = SPP.apply_placement_fix(p, "pad_off_wall:pad1:b")
        x, y, _z = fixed["pads"][0]["b"]
        self.assertEqual(SPP.room_at(fixed["rooms"], x, y), "room_b")
        self.assertEqual(SPP.placement_rows(fixed), [])

    def test_fix_reassign_raises_when_spawn_outside_every_room(self):
        p = base_project()
        p["zombie_spawns"][0]["pos"] = [5000, 5000, 0]
        with self.assertRaises(ValueError):
            SPP.apply_placement_fix(p, "spawn_room:zombie_spawns:zs1")

    def test_unknown_fix_raises(self):
        with self.assertRaises(ValueError):
            SPP.apply_placement_fix(base_project(), "nope:zombie_spawns:zs1")
        with self.assertRaises(ValueError):
            SPP.apply_placement_fix(base_project(), "spawn_room:zombie_spawns:zs99")

    def test_fix_labels(self):
        self.assertEqual(SPP.fix_label("spawn_room:zombie_spawns:zs1"),
                         "Reassign spawn room")
        self.assertEqual(SPP.fix_label("pad_off_wall:pad1:b"),
                         "Move pad end off wall")
        self.assertEqual(SPP.fix_label(""), "")




class StackedLevelsTest(unittest.TestCase):
    """Claude merge 12-01: stacked levels share x / y; rooms are matched by height."""

    def proj(self):
        lo = {"x0": 0, "y0": 0, "x1": 512, "y1": 512, "floor_z": 0, "ceiling_z": 128}
        hi = {"x0": 64, "y0": 64, "x1": 448, "y1": 448, "floor_z": 160, "ceiling_z": 288}
        return {"rooms": [{"id": "ground", "bounds": lo}, {"id": "upper", "bounds": hi}],
                "walls": [], "player_spawns": [],
                "zombie_spawns": [{"id": "z1", "pos": [256, 256, 8], "room": "ground"},
                                  {"id": "z2", "pos": [256, 256, 168], "room": "upper"}],
                "pads": [{"id": "p1", "a": [256, 256, 8], "b": [256, 256, 168]}]}

    def test_no_false_rows_on_stacked_rooms(self):
        self.assertEqual(SPP.placement_rows(self.proj()), [])

    def test_wrong_level_name_flagged(self):
        P = self.proj()
        P["zombie_spawns"][1]["room"] = "ground"
        rows = SPP.placement_rows(P)
        self.assertEqual([(r["kind"], r["id"]) for r in rows], [("spawn room", "z2")])
        fixed, _note = SPP.apply_placement_fix(P, rows[0]["fix"])
        self.assertEqual(fixed["zombie_spawns"][1]["room"], "upper")


if __name__ == "__main__":
    unittest.main()
