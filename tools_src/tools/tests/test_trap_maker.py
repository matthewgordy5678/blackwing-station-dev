r"""Tests for trap_maker.py - synthetic data + real repo fixture slice.

Real data: tests/fixture_blackwing_small.json is a slice of the real project
tools_src/data/maps/imp_blackwing.json @ 700d62e (27 rooms, 289 walls, 18 doors,
the power-switch prop mprop140 and the workbench prop mprop196). Every real-data
test names the fixture fact it checks. The same fixture ships with
gameplay_features.py, so the parity tests below compare against that module
when it is importable (skipped otherwise).
Run: py -3.12 -m unittest tools/tests/test_trap_maker.py -v   (from blackwing_bo7_prototype)
12-01 merge (main PC): moved into tools\tests (fixture in tests\fixtures\muse_makers), target checks go through
data\game_targets.json, CLI tests write to a temp folder; added: "BO3" (upper case) refused, --out == project refused.
"""
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import trap_maker as TM  # noqa: E402

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "fixtures", "muse_makers", "trap_fixture_blackwing_small.json")

# gameplay_features.py (Muse's unmerged gameplay_features.zip) - parity tests skip when it is not in tools\.
GF_DIR = TOOLS


def synth_project():
    """Two rooms joined by a door, one isolated room, one wall, one pad."""
    return {
        "map": "synth", "title": "Synthetic", "anchor_bo3": [0.0, 0.0, 0.0],
        "anchor_bo7": [0.0, 0.0, 0.0],
        "rooms": [
            {"id": "r1", "name": "start", "level": 0,
             "bounds": {"x0": 0.0, "y0": 0.0, "x1": 512.0, "y1": 512.0, "floor_z": 0.0, "ceiling_z": 256.0}},
            {"id": "r2", "name": "next", "level": 0,
             "bounds": {"x0": 512.0, "y0": 0.0, "x1": 1024.0, "y1": 512.0, "floor_z": 0.0, "ceiling_z": 256.0}},
            {"id": "r3", "name": "isolated", "level": 0,
             "bounds": {"x0": 2000.0, "y0": 2000.0, "x1": 2512.0, "y1": 2512.0, "floor_z": 0.0, "ceiling_z": 256.0}},
        ],
        "walls": [
            {"id": "w1", "room": "r1", "purpose": "wall", "targetname": "",
             "center": [256.0, 256.0, 128.0], "half": [64.0, 64.0, 128.0], "yaw": 0.0,
             "band": [0.0, 256.0], "src": "imported", "kind": "imported"},
            {"id": "wdoor", "room": "r1", "purpose": "door", "targetname": "door1",
             "center": [512.0, 256.0, 128.0], "half": [8.0, 128.0, 128.0], "yaw": 0.0,
             "band": [0.0, 256.0], "src": "imported", "kind": "imported"},
        ],
        "doors": [{"id": "door1", "price": 1000, "zone_a": "z1", "zone_b": "z2",
                   "opens": ["r1", "r2"],
                   "trigger": {"center": [512.0, 256.0, 48.0], "half": [64.0, 128.0, 48.0]}}],
        "pads": [{"id": "pad1", "a": [100.0, 100.0, 16.0], "b": [2100.0, 2100.0, 0.0]}],
        "buys": [], "perks": [], "zombie_spawns": [],
        "player_spawns": [{"id": "ps1", "pos": [100.0, 100.0, 8.0], "room": "r1"}],
        "props": [],
        "import": {"start_offset": [100.0, 100.0]},
    }


def bad_texts(rows, level="bad"):
    return [r["text"] for r in rows if r["level"] == level]


def import_gameplay_features():
    """gameplay_features.py if its folder is present, else None (parity skipped)."""
    gf_path = os.path.join(GF_DIR, "gameplay_features.py")
    if not os.path.isfile(gf_path):
        return None
    if GF_DIR not in sys.path:
        sys.path.insert(0, os.path.abspath(GF_DIR))
    import gameplay_features as GF
    return GF


class TestKinds(unittest.TestCase):
    def test_all_three_kinds_accepted(self):
        p = synth_project()
        for kind in ("electric", "fire", "spin"):
            t = TM.add_trap(p, [100.0, 400.0, 0.0], kind)
            self.assertEqual(t["kind"], kind)
        self.assertEqual([t["kind"] for t in p["traps"]], ["electric", "fire", "spin"])

    def test_unknown_kind_refused(self):
        for kind in ("flinger", "ice", "Electric", "ELECTRIC", "", "  ", None):
            with self.assertRaises(ValueError, msg=repr(kind)):
                TM.add_trap(synth_project(), [100.0, 400.0, 0.0], kind)

    def test_kind_constants(self):
        self.assertEqual(TM.TRAP_KINDS, ("electric", "fire", "spin"))

    def test_edit_kind_to_unknown_refused(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "fire")
        with self.assertRaises(ValueError):
            TM.edit_trap(p, "trap1", kind="flinger")
        rec = TM.edit_trap(p, "trap1", kind="spin")
        self.assertEqual(rec["kind"], "spin")

    def test_hand_built_unknown_kind_flagged_bad(self):
        p = synth_project()
        p["traps"] = [{"id": "trap1", "kind": "flinger", "pos": [100.0, 400.0, 0.0],
                       "room": "r1", "cost": 1000}]
        self.assertTrue(any("not one of electric, fire, spin" in t
                            for t in bad_texts(TM.validate_traps(p))))


class TestCrud(unittest.TestCase):
    def test_add_trap_defaults(self):
        p = synth_project()
        t = TM.add_trap(p, [100.0, 400.0, 0.0], "electric")
        self.assertEqual(t["id"], "trap1")
        self.assertEqual(t["room"], "r1")
        self.assertEqual(t["cost"], 1000)
        self.assertEqual(t["model"], "-")
        self.assertEqual(t["cooldown_s"], 30.0)
        self.assertEqual(t["duration_s"], 10.0)
        self.assertFalse(t["requires_power"])
        self.assertEqual(t["label"], "electric trap")
        self.assertNotIn("affects_room", t)

    def test_add_trap_full_record(self):
        p = synth_project()
        t = TM.add_trap(p, [700.0, 100.0, 0.0], "fire", cost=1500, cooldown_s=45,
                        duration_s=12, requires_power=True, affects_room="r2",
                        label="Fire corridor", model="t10_zm_trap_fire")
        self.assertEqual(t["cooldown_s"], 45.0)
        self.assertEqual(t["duration_s"], 12.0)
        self.assertTrue(t["requires_power"])
        self.assertEqual(t["affects_room"], "r2")
        self.assertEqual(t["label"], "Fire corridor")

    def test_add_trap_bad_pos(self):
        with self.assertRaises(ValueError):
            TM.add_trap(synth_project(), [1, 2], "fire")

    def test_add_trap_bad_cooldown(self):
        with self.assertRaises(ValueError):
            TM.add_trap(synth_project(), [100.0, 400.0, 0.0], "fire", cooldown_s=-1)
        with self.assertRaises(ValueError):
            TM.add_trap(synth_project(), [100.0, 400.0, 0.0], "fire", duration_s="long")

    def test_add_trap_duplicate_refused(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "electric", fid="trap1")
        with self.assertRaises(ValueError):
            TM.add_trap(p, [120.0, 400.0, 0.0], "fire", fid="trap1")
        rec = TM.add_trap(p, [120.0, 400.0, 0.0], "fire", fid="trap1", overwrite=True)
        self.assertEqual(rec["pos"], [120.0, 400.0, 0.0])
        self.assertEqual(rec["kind"], "fire")

    def test_edit_and_remove(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "electric", cost=1000)
        rec = TM.edit_trap(p, "trap1", cost=2000, cooldown_s=60)
        self.assertEqual(rec["cost"], 2000)
        self.assertEqual(rec["cooldown_s"], 60)
        with self.assertRaises(ValueError):
            TM.edit_trap(p, "trap1", bogus=1)
        with self.assertRaises(ValueError):
            TM.edit_trap(p, "nope", cost=1)
        self.assertEqual(TM.remove_trap(p, "trap1"), 1)
        self.assertEqual(TM.remove_trap(p, "trap1"), 0)

    def test_next_id_skips_used(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "fire", fid="trap2")
        self.assertEqual(TM.next_id(p, "traps", "trap"), "trap1")

    def test_list_traps(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "electric", cost=1000)
        TM.add_trap(p, [700.0, 100.0, 0.0], "spin", cost=750, cooldown_s=20)
        rows = TM.list_traps(p)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["kind"], "spin")
        self.assertEqual(rows[1]["cooldown_s"], 20.0)


class TestGeometry(unittest.TestCase):
    def test_room_at_start_and_next(self):
        p = synth_project()
        self.assertEqual(TM.room_at(p["rooms"], 100, 100), "r1")
        self.assertEqual(TM.room_at(p["rooms"], 700, 100), "r2")
        self.assertIsNone(TM.room_at(p["rooms"], 1500, 1500))

    def test_wall_at_inside_and_outside(self):
        p = synth_project()
        w = TM.wall_at(p["walls"], 256, 256, 128, margin=0.0)
        self.assertIsNotNone(w)
        self.assertEqual(w["id"], "w1")
        self.assertIsNone(TM.wall_at(p["walls"], 100, 100, 128, margin=0.0))
        self.assertIsNotNone(TM.wall_at(p["walls"], 256 + 64 + 20, 256, 128, margin=24.0))

    def test_wall_at_z_band(self):
        p = synth_project()
        self.assertIsNone(TM.wall_at(p["walls"], 256, 256, 400, margin=0.0))
        self.assertIsNotNone(TM.wall_at(p["walls"], 256, 256, 200, margin=0.0))


class TestReachability(unittest.TestCase):
    def test_start_room_free(self):
        self.assertEqual(TM.reachable_rooms(synth_project())["r1"], [])

    def test_door_room_needs_door(self):
        self.assertEqual(TM.reachable_rooms(synth_project())["r2"], ["door1"])

    def test_pad_room_reachable_free(self):
        self.assertEqual(TM.reachable_rooms(synth_project())["r3"], [])

    def test_isolated_without_pad_unreachable(self):
        p = synth_project()
        p["pads"] = []
        reach = TM.reachable_rooms(p)
        self.assertNotIn("r3", reach)
        self.assertIn("r2", reach)


class TestValidationSynthetic(unittest.TestCase):
    def test_clean_project_passes(self):
        p = synth_project()
        p["power_switches"] = [{"id": "power1", "pos": [100.0, 100.0, 0.0]}]
        TM.add_trap(p, [100.0, 400.0, 0.0], "electric", cost=1000, requires_power=True)
        TM.add_trap(p, [700.0, 100.0, 0.0], "fire", cost=1500, cooldown_s=45, duration_s=12)
        TM.add_trap(p, [2100.0, 2100.0, 0.0], "spin", cost=750)
        rows = TM.validate_traps(p)
        self.assertEqual(bad_texts(rows), [], rows)
        # use-point-only traps report info, not bad
        self.assertTrue(all(r["level"] == "info" for r in rows if "no model" in r["text"]))

    def test_row_shape_matches_map_maker_core(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "electric")
        rows = TM.validate_traps(p)
        for r in rows:
            self.assertEqual(set(r.keys()), {"level", "kind", "text", "layer", "id", "fix"})
            self.assertEqual(r["layer"], "traps")

    def test_trap_outside_every_room(self):
        p = synth_project()
        TM.add_trap(p, [1500.0, 1500.0, 0.0], "fire")
        self.assertTrue(any("outside every room" in t for t in bad_texts(TM.validate_traps(p))))

    def test_trap_in_wall(self):
        p = synth_project()
        TM.add_trap(p, [256.0, 256.0, 128.0], "fire")
        self.assertTrue(any("inside wall w1" in t for t in bad_texts(TM.validate_traps(p))))

    def test_trap_wrong_room_declared(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "fire", room="r2")
        self.assertTrue(any("names room r2 but stands in r1" in t for t in bad_texts(TM.validate_traps(p))))

    def test_trap_unknown_room_declared(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "fire", room="r99")
        self.assertTrue(any("unknown room r99" in t for t in bad_texts(TM.validate_traps(p))))

    def test_trap_unreachable_room(self):
        p = synth_project()
        p["pads"] = []
        TM.add_trap(p, [2100.0, 2100.0, 0.0], "fire")
        self.assertTrue(any("no door/pad route" in t or "unreachable" in t
                            for t in bad_texts(TM.validate_traps(p))))

    def test_trap_z_outside_room_height(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 300.0], "fire")
        self.assertTrue(any("outside room r1 height" in t for t in bad_texts(TM.validate_traps(p))))

    def test_trap_requires_power_without_switch(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "electric", requires_power=True)
        self.assertTrue(any("requires power but the map has no power switch" in t
                            for t in bad_texts(TM.validate_traps(p))))

    def test_trap_requires_power_with_switch_passes(self):
        p = synth_project()
        p["power_switches"] = [{"id": "power1", "pos": [100.0, 100.0, 0.0]}]
        TM.add_trap(p, [100.0, 400.0, 0.0], "electric", requires_power=True)
        self.assertEqual(bad_texts(TM.validate_traps(p)), [])

    def test_negative_and_fractional_cost(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "fire", cost=-5)
        self.assertTrue(any("cost -5 is negative" in t for t in bad_texts(TM.validate_traps(p))))
        p2 = synth_project()
        TM.add_trap(p2, [100.0, 400.0, 0.0], "fire", cost=1500.5)
        rows = TM.validate_traps(p2)
        self.assertEqual(bad_texts(rows), [])
        self.assertTrue(any("not a whole number" in r["text"] for r in rows if r["level"] == "warn"))

    def test_bad_cooldown_and_duration(self):
        p = synth_project()
        p["traps"] = [{"id": "trap1", "kind": "electric", "pos": [100.0, 400.0, 0.0],
                       "room": "r1", "cost": 1000, "cooldown_s": -30, "duration_s": "long"}]
        bad = bad_texts(TM.validate_traps(p))
        self.assertTrue(any("cooldown_s -30" in t for t in bad))
        self.assertTrue(any("duration_s 'long'" in t for t in bad))

    def test_missing_cooldown_not_an_error(self):
        # hand-built record without cooldown/duration: validated only when present
        p = synth_project()
        p["traps"] = [{"id": "trap1", "kind": "electric", "pos": [100.0, 400.0, 0.0],
                       "room": "r1", "cost": 1000}]
        self.assertEqual(bad_texts(TM.validate_traps(p)), [])

    def test_unknown_affects_room(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "fire", affects_room="r99")
        self.assertTrue(any("affects unknown room r99" in t for t in bad_texts(TM.validate_traps(p))))

    def test_duplicate_id_across_layers(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "fire", fid="door1")
        self.assertTrue(any("already a doors id" in t for t in bad_texts(TM.validate_traps(p))))

    def test_duplicate_trap_id(self):
        p = synth_project()
        p["traps"] = [
            {"id": "trap1", "kind": "fire", "pos": [100.0, 400.0, 0.0], "room": "r1", "cost": 1000},
            {"id": "trap1", "kind": "spin", "pos": [700.0, 100.0, 0.0], "room": "r2", "cost": 1000},
        ]
        self.assertTrue(any("used 2 times" in t for t in bad_texts(TM.validate_traps(p))))

    def test_non_gsc_safe_id(self):
        with self.assertRaises(ValueError):
            TM.add_trap(synth_project(), [100.0, 400.0, 0.0], "fire", fid="trap 1")
        p = synth_project()
        p["traps"] = [{"id": "trap 1", "kind": "fire", "pos": [100.0, 400.0, 0.0],
                       "room": "r1", "cost": 1000}]
        self.assertTrue(any("not GSC-safe" in t for t in bad_texts(TM.validate_traps(p))))

    def test_crowded_use_points_warn(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "electric")
        TM.add_trap(p, [140.0, 400.0, 0.0], "fire")   # 40 units apart (< 80)
        rows = TM.validate_traps(p)
        self.assertEqual(bad_texts(rows), [])
        self.assertTrue(any("40 units apart" in r["text"] and "nearer one first" in r["text"]
                            for r in rows if r["level"] == "warn"))

    def test_spaced_use_points_no_warn(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "electric")
        TM.add_trap(p, [700.0, 100.0, 0.0], "fire")
        rows = TM.validate_traps(p)
        self.assertFalse(any("units apart" in r["text"] for r in rows))


class TestRowsAndGsc(unittest.TestCase):
    def test_machine_rows_format(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "electric", cost=1000)
        TM.add_trap(p, [700.0, 100.0, 0.0], "fire", cost=1500, cooldown_s=45)
        TM.add_trap(p, [700.0, 400.0, 0.0], "spin", cost=750)
        rows = TM.machine_rows_for_traps(p)
        self.assertEqual(len(rows), 3)
        # import-path machine-row format: kind,what,cost,dx,dy,dz,yaw,model,label (9 fields)
        # ip_machnear reads uf[0]=kind, uf[2]=cost, uf[3..5]=dx,dy,dz, uf[8]=label
        for r in rows:
            f = r.split(",")
            self.assertEqual(len(f), 9, r)
            int(f[2])
            for v in f[3:6]:
                float(v)
        self.assertEqual(rows[0], "trap,trap1,1000,100.0,400.0,0.0,0,-,electric trap")
        self.assertEqual(rows[1], "trap,trap2,1500,700.0,100.0,0.0,0,-,fire trap")
        self.assertEqual(rows[2], "trap,trap3,750,700.0,400.0,0.0,0,-,spin trap")

    def test_machine_rows_empty_project(self):
        self.assertEqual(TM.machine_rows_for_traps(synth_project()), [])

    def test_gsc_patch_has_no_literal_zero(self):
        patch = TM.gsc_patch()
        self.assertIn("trap_maker", patch["machine_rows_hook"])
        # trap_init legitimately has no int("...") (it is only "= [];"); the
        # no-literal-zero rule applies to the GSC statements in muse_trap.
        self.assertIn("level.gp_@KEY@_trap_on = [];", patch["trap_init"])
        self.assertIn('int("', patch["muse_trap"])
        self.assertNotRegex(patch["muse_trap"], r"(?<![\w\".\d])0(?![\w\".\d])")
        self.assertIn("level.gp_@KEY@_trap_on", patch["trap_init"])
        self.assertIn('level.gp_@KEY@_trap_on[self.gp_@KEY@_mf[1]] = int("1");', patch["muse_trap"])
        self.assertIn('iprintlnbold("Trap armed: " + self.gp_@KEY@_mf[8]);', patch["muse_trap"])
        self.assertIn('gp_@KEY@_log("trap", "trap " + self.gp_@KEY@_mf[1] + " armed");', patch["muse_trap"])

    def test_effect_gap_is_named(self):
        self.assertIn("trap_on", TM.EFFECT_THREAD_GAP)
        self.assertIn("duration_s", TM.EFFECT_THREAD_GAP)
        self.assertIn("cooldown_s", TM.EFFECT_THREAD_GAP)
        self.assertIn("no zombie-damage", TM.EFFECT_THREAD_GAP)


class TestTargets(unittest.TestCase):
    def test_default_target_is_bo7(self):
        self.assertEqual(TM.validate_target("bo7"), "bo7")

    def test_bo3_validates(self):
        self.assertEqual(TM.validate_target("bo3"), "bo3")
        self.assertEqual(TM.validate_target("BO3"), "bo3")

    def test_unknown_target_raises(self):
        for bad in ("bo8", "", "xbox", None, 7, "bo7+"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                TM.validate_target(bad)

    def test_other_and_blocked_games_refused(self):
        # game_targets knows WaW / BO1 ..., but the trap maker only writes bo7 / bo3; BO6 is blocked outright
        for bad in ("waw", "bo1", "bo6", "coldwar"):
            with self.assertRaises(ValueError, msg=bad):
                TM.validate_target(bad)
        self.assertEqual(TM.validate_target(" BO3 "), "bo3")

    def test_bo3_upper_case_rows_refused(self):
        # 12-01 merge fix: "BO3" used to pass validate_target and then miss the == "bo3" check (rows were emitted)
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "electric")
        with self.assertRaises(ValueError):
            TM.machine_rows_for_traps(p, target="BO3")
        with self.assertRaises(ValueError):
            TM.gsc_patch(target="BO3")

    def test_bo3_rows_refused(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "electric")
        with self.assertRaises(ValueError) as ctx:
            TM.machine_rows_for_traps(p, target="bo3")
        self.assertIn("No BO3 trap format is proven", str(ctx.exception))

    def test_bo3_gsc_refused(self):
        with self.assertRaises(ValueError) as ctx:
            TM.gsc_patch(target="bo3")
        self.assertIn("No BO3 trap format is proven", str(ctx.exception))

    def test_bo3_crud_and_validate_work(self):
        # BO3 is data + validation only: editing and validating must work
        p = synth_project()
        p["power_switches"] = [{"id": "power1", "pos": [100.0, 100.0, 0.0]}]
        TM.add_trap(p, [100.0, 400.0, 0.0], "electric", requires_power=True)
        self.assertEqual(bad_texts(TM.validate_traps(p)), [])
        self.assertEqual(TM.bo3_status()["emits"], "data + validation only")
        self.assertIn("zero 'trap' hits", TM.bo3_status()["proven_in_repo"])

    def test_bo7_rows_byte_identical_regardless_of_target_arg(self):
        p = synth_project()
        TM.add_trap(p, [100.0, 400.0, 0.0], "electric")
        self.assertEqual(TM.machine_rows_for_traps(p),
                         TM.machine_rows_for_traps(p, target="bo7"))


class TestGameplayFeaturesParity(unittest.TestCase):
    """trap_maker must emit the same trap data + GSC patch text as
    gameplay_features.py. Skipped when that module is not on disk."""

    def setUp(self):
        self.GF = import_gameplay_features()
        if self.GF is None:
            self.skipTest("gameplay_features.py not present")

    def test_trap_rows_byte_identical(self):
        p = synth_project()
        p["power_switches"] = [{"id": "power1", "pos": [100.0, 100.0, 0.0]}]
        TM.add_trap(p, [100.0, 400.0, 0.0], "electric", cost=1000, requires_power=True)
        TM.add_trap(p, [700.0, 100.0, 0.0], "fire", cost=1500, cooldown_s=45, duration_s=12)
        TM.add_trap(p, [700.0, 400.0, 0.0], "spin", cost=750)
        gf_rows = [r for r in self.GF.machine_rows_for_features(p) if r.startswith("trap,")]
        tm_rows = TM.machine_rows_for_traps(p)
        self.assertEqual(tm_rows, gf_rows)

    def test_trap_record_shape_compatible(self):
        # a trap_maker record validates clean under gameplay_features too
        p = synth_project()
        p["power_switches"] = [{"id": "power1", "pos": [100.0, 100.0, 0.0]}]
        TM.add_trap(p, [100.0, 400.0, 0.0], "electric", cost=1000, requires_power=True)
        gf_bad = [r for r in self.GF.validate_features(p) if r["level"] == "bad"]
        self.assertEqual(gf_bad, [])

    def test_muse_trap_branch_byte_identical(self):
        gf = self.GF.gsc_patch()["muse_power_trap"]
        marker = '    if (self.gp_@KEY@_mk == "trap")\n'
        i = gf.index(marker)
        gf_trap_branch = gf[i:]
        self.assertEqual(TM.gsc_patch()["muse_trap"], gf_trap_branch)

    def test_trap_init_line_present_in_gf_patch(self):
        self.assertIn("level.gp_@KEY@_trap_on = [];",
                      self.GF.gsc_patch()["power_init"])
        self.assertIn("level.gp_@KEY@_trap_on = [];", TM.gsc_patch()["trap_init"])


class TestRealFixture(unittest.TestCase):
    def setUp(self):
        if not os.path.isfile(FIXTURE):
            self.skipTest("fixture missing: %s" % FIXTURE)
        with open(FIXTURE, encoding="utf-8") as f:
            self.proj = json.load(f)

    def test_fixture_shape(self):
        self.assertEqual(len(self.proj["rooms"]), 27)
        self.assertEqual(len(self.proj["walls"]), 289)
        self.assertEqual(len(self.proj["doors"]), 18)

    def test_all_three_kinds_at_real_spots_pass(self):
        # floor spots in r113/r94 that are clear of walls (margin 48), verified
        # against the fixture walls (same spots as gameplay_features README)
        p = copy.deepcopy(self.proj)
        p["power_switches"] = [{"id": "power1", "pos": [2080.0, 2080.0, 0.0]}]
        TM.add_trap(p, [2336.0, 2080.0, 0.0], "electric", cost=1000, requires_power=True)
        TM.add_trap(p, [2400.0, 2400.0, 0.0], "fire", cost=1500, cooldown_s=45, duration_s=12)
        TM.add_trap(p, [32.0, 3104.0, 0.0], "spin", cost=750, affects_room="r94")
        rows = TM.validate_traps(p)
        self.assertEqual(bad_texts(rows), [], rows)

    def test_trap_on_real_power_prop_pos_fails_inside_wall(self):
        # real fact: imp_blackwing.json mprop140 (power_switch -> t10_zm_power_switch)
        # pos [2809, 2816, 0] is INSIDE wall iw2805 (margin 0) - a use-point placed
        # exactly on a wall-mounted prop correctly fails validation. With the
        # 24-unit margin the first wall hit in fixture order is iw2800, also in
        # r113, so the test matches on the iw28* prefix.
        p = copy.deepcopy(self.proj)
        prop = next(x for x in p["props"] if x["id"] == "mprop140")
        TM.add_trap(p, list(prop["pos"]), "electric")
        self.assertTrue(any("inside wall iw28" in t for t in bad_texts(TM.validate_traps(p))))

    def test_real_rows_use_real_anchor(self):
        p = copy.deepcopy(self.proj)
        TM.add_trap(p, [2336.0, 2080.0, 0.0], "electric", cost=1000)
        rows = TM.machine_rows_for_traps(p)
        # anchor_bo3 is [-304, -240, 0]: offsets are 2640.0, 2320.0, 0.0
        self.assertEqual(rows[0], "trap,trap1,1000,2640.0,2320.0,0.0,0,-,electric trap")

    def test_real_trap_rooms_are_reachable(self):
        reach = TM.reachable_rooms(self.proj)
        self.assertIn("r113", reach)
        self.assertIn("r94", reach)

    def test_start_room_is_r65(self):
        # real fact: player spawn ps1 (-304, -240) sits in room r65
        self.assertEqual(TM.room_at(self.proj["rooms"], -304, -240), "r65")


class TestPatchedMapImport(unittest.TestCase):
    """End-to-end: the PATCHED map_import.py (patches/map_import_trap_maker.patch
    applied to the b4b3578 file) generates a pack GSC containing the trap rows
    and the trap branch. Skipped unless TRAP_MAKER_MAP_IMPORT points at a
    directory with map_import_patched.py + the repo modules it imports
    (map_maker_core.py, bo3_room_to_bo7_geo.py, bw_paths.py, import_sources.py,
    map_import_marker_checks.py, spawn_placer.py, nav_survey.py)."""

    def test_patched_gen_import_gsc(self):
        e2e = os.environ.get("TRAP_MAKER_MAP_IMPORT")
        if not e2e or not os.path.isfile(os.path.join(e2e, "map_import_patched.py")):
            self.skipTest("patched map_import.py scratch dir absent (TRAP_MAKER_MAP_IMPORT)")
        if not os.path.isfile(FIXTURE):
            self.skipTest("fixture missing: %s" % FIXTURE)
        sys.path.insert(0, e2e)
        import map_import_patched as MI
        import map_maker_core as MC
        with open(FIXTURE, encoding="utf-8") as f:
            proj = json.load(f)
        proj["power_switches"] = [{"id": "power1", "pos": [2080.0, 2080.0, 0.0]}]
        TM.add_trap(proj, [2336.0, 2080.0, 0.0], "electric", cost=1000, requires_power=True)
        TM.add_trap(proj, [2400.0, 2400.0, 0.0], "fire", cost=1500, cooldown_s=45, duration_s=12)
        TM.add_trap(proj, [2600.0, 2400.0, 0.0], "spin", cost=750)
        plan = MC.synthetic_plan(proj)
        gsc, _n = MI.gen_import_gsc(proj, plan, 200)
        self.assertIn("trap,trap1,1000,2640.0,2320.0,0.0,0,-,electric trap", gsc)
        self.assertIn("trap,trap2,1500,2704.0,2640.0,0.0,0,-,fire trap", gsc)
        self.assertIn("trap,trap3,750,2904.0,2640.0,0.0,0,-,spin trap", gsc)
        self.assertIn('level.gp_imp_blackwing_trap_on = [];', gsc)
        self.assertIn('level.gp_imp_blackwing_trap_on[self.gp_imp_blackwing_mf[1]] = int("1");', gsc)
        self.assertIn('iprintlnbold("Trap armed: " + self.gp_imp_blackwing_mf[8]);', gsc)
        self.assertIn('gp_imp_blackwing_log("trap", "trap " + self.gp_imp_blackwing_mf[1] + " armed");', gsc)


class TestCli(unittest.TestCase):
    """CLI runs tools\\trap_maker.py with -I; every file goes to a temp folder (here = that folder)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="trapmaker_cli_")
        os.makedirs(os.path.join(self.tmp, "tests"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *args):
        import subprocess
        return subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "trap_maker.py")] + list(args),
                              capture_output=True, text=True, cwd=self.tmp)

    def test_cli_out_equal_to_project_refused(self):
        path = os.path.join(self.tmp, "p.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(synth_project(), f)
        r = self.run_cli(path, "--add-trap", "fire", "100", "400", "0", "--out", path)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        with open(path, encoding="utf-8") as f:
            self.assertNotIn("traps", json.load(f))

    def test_cli_validate_and_list(self):
        import subprocess
        here = self.tmp
        path = os.path.join(here, "tests", "_cli_tmp.json")
        outp = os.path.join(here, "tests", "_cli_out.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(synth_project(), f)
        try:
            r = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "trap_maker.py"), path, "--list", "--validate"],
                               capture_output=True, text=True, cwd=here)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("no traps", r.stdout)
            self.assertIn("0 bad", r.stdout)
            # --add-trap --out writes a copy; the input file must be untouched
            r = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "trap_maker.py"), path,
                                "--add-trap", "electric", "100", "400", "0",
                                "--trap-cost", "1000", "--out", outp],
                               capture_output=True, text=True, cwd=here)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("added trap trap1 (electric)", r.stdout)
            with open(path, encoding="utf-8") as f:
                self.assertNotIn("traps", json.load(f))
            with open(outp, encoding="utf-8") as f:
                saved = json.load(f)
            self.assertEqual(saved["traps"][0]["id"], "trap1")
            self.assertEqual(saved["traps"][0]["cooldown_s"], 30.0)
        finally:
            for p in (path, outp):
                if os.path.exists(p):
                    os.unlink(p)

    def test_cli_unknown_kind_refused(self):
        import subprocess
        here = self.tmp
        path = os.path.join(here, "tests", "_cli_tmp2.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(synth_project(), f)
        try:
            r = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "trap_maker.py"), path,
                                "--add-trap", "flinger", "100", "400", "0",
                                "--out", os.path.join(here, "tests", "_cli_out2.json")],
                               capture_output=True, text=True, cwd=here)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("not one of electric, fire, spin", r.stdout + r.stderr)
        finally:
            if os.path.exists(path):
                os.unlink(path)
            out2 = os.path.join(here, "tests", "_cli_out2.json")
            if os.path.exists(out2):
                os.unlink(out2)

    def test_cli_bo3_rows_refused(self):
        import subprocess
        here = self.tmp
        path = os.path.join(here, "tests", "_cli_tmp3.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(synth_project(), f)
        try:
            r = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "trap_maker.py"), path,
                                "--target", "bo3", "--rows"],
                               capture_output=True, text=True, cwd=here)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("refusing to emit trap rows for target bo3", r.stdout)
            r = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "trap_maker.py"), path,
                                "--target", "bogus", "--list"],
                               capture_output=True, text=True, cwd=here)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("unknown target", r.stdout)
        finally:
            if os.path.exists(path):
                os.unlink(path)

    def test_cli_gsc_prints_trap_branch(self):
        import subprocess
        here = self.tmp
        path = os.path.join(here, "tests", "_cli_tmp4.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(synth_project(), f)
        try:
            r = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "trap_maker.py"), path, "--gsc"],
                               capture_output=True, text=True, cwd=here)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('level.gp_@KEY@_trap_on[self.gp_@KEY@_mf[1]] = int("1");', r.stdout)
        finally:
            if os.path.exists(path):
                os.unlink(path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
