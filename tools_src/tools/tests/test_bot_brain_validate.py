"""Tests for bot_brain_validate.py (stdlib unittest only).

Run:  py -3 -m unittest discover -s tests -v
Every case uses synthetic files in a temp dir -- no repo, no BO7, no network.
A test FAILS if a raw traceback escapes where a named BotBrainError (or a
(level, text) problem) is expected: that is exactly the bug being fixed.
"""
import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bot_brain_validate as B


def valid_brain():
    """Minimal valid brain dict (same shape as core.defaults(), trimmed)."""
    return {
        "version": 1,
        "globals": {"tick_ms": 250, "max_tick": 16},
        "personality_order": ["chatty", "hothead", "careful", "quiet"],
        "profiles": [
            {"name": "Veteran", "mix": 3, "perks": ["juggernog", "quick_revive"], "pers": "deal"},
            {"name": "Rookie", "mix": 2, "perks": ["juggernog"], "pers": "chatty"},
        ],
        "assign": {"mode": "all", "all": "Veteran", "era": {"2": "Veteran"},
                   "role": ["Veteran", "Rookie", "Veteran", "Rookie"], "slots": {}, "heroes": {}},
        "perks": [{"id": "juggernog"}, {"id": "quick_revive"}],
        "walls": [{"name": "SMG off the wall", "cost": 1000, "dmg": 10, "from": 2}],
        "chat": {"joined": ["Ready."]},
    }


class LoadCheckedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = os.path.join(self.tmp.name, "brain.json")

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, text):
        with open(self.p, "w", encoding="utf-8") as fh:
            fh.write(text)

    def test_missing_file_is_named_error(self):
        with self.assertRaises(B.BotBrainError) as cm:
            B.load_checked(os.path.join(self.tmp.name, "nope.json"))
        self.assertIn("not found", str(cm.exception))
        self.assertIn("defaults", str(cm.exception))

    def test_invalid_json_names_line_and_col(self):
        self._write('{"profiles": [oops]}')
        with self.assertRaises(B.BotBrainError) as cm:
            B.load_checked(self.p)
        self.assertIn("not valid JSON", str(cm.exception))
        self.assertIn("line 1", str(cm.exception))

    def test_top_level_list_is_named_error(self):
        self._write('[1, 2, 3]')
        with self.assertRaises(B.BotBrainError) as cm:
            B.load_checked(self.p)
        self.assertIn("top level", str(cm.exception))

    def test_profiles_string_is_named_error_not_attributeerror(self):
        self._write('{"profiles": "nope"}')
        with self.assertRaises(B.BotBrainError) as cm:
            B.load_checked(self.p)
        self.assertIn("'profiles' must be list", str(cm.exception))

    def test_assign_string_is_named_error(self):
        self._write('{"profiles": [], "assign": "nope"}')
        with self.assertRaises(B.BotBrainError) as cm:
            B.load_checked(self.p)
        self.assertIn("'assign' must be dict", str(cm.exception))

    def test_chat_list_is_named_error(self):
        self._write('{"profiles": [], "chat": ["x"]}')
        with self.assertRaises(B.BotBrainError) as cm:
            B.load_checked(self.p)
        self.assertIn("'chat' must be dict", str(cm.exception))

    def test_globals_perks_walls_wrong_types(self):
        for bad in ('{"profiles": [], "globals": []}',
                    '{"profiles": [], "perks": {}}',
                    '{"profiles": [], "walls": "nope"}'):
            self._write(bad)
            with self.assertRaises(B.BotBrainError, msg=bad):
                B.load_checked(self.p)

    def test_profile_entry_not_a_dict(self):
        self._write('{"profiles": ["Veteran"]}')
        with self.assertRaises(B.BotBrainError) as cm:
            B.load_checked(self.p)
        self.assertIn("profiles[0]", str(cm.exception))

    def test_assign_subkey_wrong_type(self):
        self._write('{"profiles": [], "assign": {"era": "x", "role": "Veteran"}}')
        with self.assertRaises(B.BotBrainError) as cm:
            B.load_checked(self.p)
        self.assertIn("assign.era", str(cm.exception))

    def test_valid_file_loads(self):
        self._write(json.dumps(valid_brain()))
        d = B.load_checked(self.p)
        self.assertEqual(d["assign"]["mode"], "all")

    def test_valid_but_incomplete_loads(self):
        # missing keys are fine -- core.normalize() fills the defaults in
        self._write('{"profiles": []}')
        d = B.load_checked(self.p)
        self.assertEqual(d["profiles"], [])


class ExtraProblemsTests(unittest.TestCase):
    def _probs(self, d, **kw):
        return B.extra_problems(copy.deepcopy(d), **kw)

    def test_valid_brain_has_zero_problems(self):
        self.assertEqual(self._probs(valid_brain()), [])

    def test_era_key_not_an_era_is_error(self):
        d = valid_brain()
        d["assign"]["era"] = {"NOT_AN_ERA": "Veteran"}
        probs = self._probs(d)
        self.assertEqual(len([p for p in probs if p[0] == "error"]), 1)
        self.assertIn("NOT_AN_ERA", probs[0][1])

    def test_era_name_key_is_error_use_the_number(self):
        d = valid_brain()
        d["assign"]["era"] = {"CALL OF DUTY": "Veteran"}
        probs = self._probs(d)
        self.assertTrue(any(p[0] == "error" and "0..8" in p[1] for p in probs))

    def test_era_numeric_keys_ok(self):
        d = valid_brain()
        d["assign"]["era"] = {"0": "Veteran", "8": "Rookie"}
        self.assertEqual(self._probs(d), [])

    def test_role_list_of_1_is_error(self):
        d = valid_brain()
        d["assign"]["role"] = ["Veteran"]
        probs = self._probs(d)
        self.assertTrue(any(p[0] == "error" and "exactly 4" in p[1] for p in probs))

    def test_role_list_of_4_ok(self):
        self.assertEqual(self._probs(valid_brain()), [])

    def test_mix_minus_3_is_error(self):
        d = valid_brain()
        d["profiles"][0]["mix"] = -3
        probs = self._probs(d)
        self.assertTrue(any(p[0] == "error" and "mix" in p[1] for p in probs))

    def test_mix_bounds(self):
        for mix, want_error in ((0, False), (99, False), (100, True), ("3", True), (True, True)):
            d = valid_brain()
            d["profiles"][0]["mix"] = mix
            probs = self._probs(d)
            self.assertEqual(any(p[0] == "error" and "mix" in p[1] for p in probs),
                             want_error, msg="mix=%r" % (mix,))

    def test_duplicate_perk_in_one_profile(self):
        d = valid_brain()
        d["profiles"][0]["perks"] = ["juggernog", "juggernog"]
        probs = self._probs(d)
        self.assertTrue(any(p[0] == "error" and "twice" in p[1] for p in probs))

    def test_personality_order_bad_entry(self):
        d = valid_brain()
        d["personality_order"] = ["chatty", "not_a_personality"]
        probs = self._probs(d)
        self.assertTrue(any(p[0] == "error" and "not_a_personality" in p[1] for p in probs))

    def test_wall_from_0_cost_minus_5(self):
        d = valid_brain()
        d["walls"] = [{"name": "Bad gun", "cost": -5, "dmg": 10, "from": 0}]
        probs = self._probs(d)
        errs = [p[1] for p in probs if p[0] == "error"]
        self.assertEqual(len(errs), 2)
        self.assertTrue(any("cost = -5" in e for e in errs))
        self.assertTrue(any("from = 0" in e for e in errs))

    def test_wall_valid_ok(self):
        self.assertEqual(self._probs(valid_brain()), [])

    def test_hero_unknown_when_roster_known(self):
        d = valid_brain()
        d["assign"]["heroes"] = {"1": 999}
        probs = self._probs(d, heroes_available={1, 2, 3})
        self.assertTrue(any(p[0] == "error" and "999" in p[1] for p in probs))

    def test_hero_known_ok(self):
        d = valid_brain()
        d["assign"]["heroes"] = {"1": 2}
        self.assertEqual(self._probs(d, heroes_available={1, 2, 3}), [])

    def test_heroes_unreadable_warns_instead_of_silently_passing(self):
        d = valid_brain()
        d["assign"]["heroes"] = {"1": 2}
        probs = self._probs(d, heroes_available=set(), heroes_unreadable=True)
        self.assertTrue(any(p[0] == "warn" and "characters.json unreadable" in p[1]
                            for p in probs))
        self.assertFalse(any(p[0] == "error" for p in probs))

    def test_heroes_unreadable_no_assignments_no_warn(self):
        # nothing assigned -> nothing was skipped -> no noise
        self.assertEqual(self._probs(valid_brain(), heroes_unreadable=True), [])

    def test_wrong_types_never_raise(self):
        # every gap shape that used to crash problems()/normalize() must
        # come back as an error, never a raw traceback
        for mutate in (
                lambda d: d.update(profiles="nope"),
                lambda d: d.update(assign="nope"),
                lambda d: d["assign"].update(role=7),
                lambda d: d["assign"].update(era="nope"),
                lambda d: d.update(walls="nope"),
                lambda d: d.update(personality_order="chatty"),
        ):
            d = valid_brain()
            mutate(d)
            try:
                probs = B.extra_problems(d)
            except Exception as e:  # noqa: BLE001
                self.fail("extra_problems raised %r on %s" % (e, d))
            self.assertTrue(probs, msg="expected an error for %s" % (d,))


class CheckFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = os.path.join(self.tmp.name, "brain.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_gap_case_file_reports_errors_no_traceback(self):
        d = valid_brain()
        d["assign"]["era"] = {"NOT_AN_ERA": "Veteran"}
        d["assign"]["role"] = ["Veteran"]
        d["profiles"][0]["mix"] = -3
        d["profiles"][0]["perks"] = ["juggernog", "juggernog"]
        d["personality_order"] = ["not_a_personality"]
        d["walls"] = [{"name": "Bad gun", "cost": -5, "dmg": 10, "from": 0}]
        with open(self.p, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
        ok, probs = B.check_file(self.p)
        self.assertFalse(ok)
        self.assertEqual(len([p for p in probs if p[0] == "error"]), 7)  # era, role, mix, dup perk, personality, wall cost, wall from

    def test_check_file_valid_ok(self):
        with open(self.p, "w", encoding="utf-8") as fh:
            json.dump(valid_brain(), fh)
        ok, probs = B.check_file(self.p)
        self.assertTrue(ok)
        self.assertEqual(probs, [])

    def test_check_file_corrupt_is_one_named_error(self):
        with open(self.p, "w", encoding="utf-8") as fh:
            fh.write('{"profiles": [oops]}')
        ok, probs = B.check_file(self.p)
        self.assertFalse(ok)
        self.assertEqual(len(probs), 1)
        self.assertIn("not valid JSON", probs[0][1])

    def test_load_heroes_unreadable(self):
        ids, unreadable = B.load_heroes(os.path.join(self.tmp.name, "nope.json"))
        self.assertEqual(ids, set())
        self.assertTrue(unreadable)

    def test_load_heroes_ok(self):
        cp = os.path.join(self.tmp.name, "characters.json")
        with open(cp, "w", encoding="utf-8") as fh:
            json.dump({"heroes": [{"idx": 1, "row": {"name": "A"}},
                                  {"idx": 2, "row": {"name": "B"}}]}, fh)
        ids, unreadable = B.load_heroes(cp)
        self.assertEqual(ids, {1, 2})
        self.assertFalse(unreadable)


class NamedWrapperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_write_vo_table_missing_gsc_is_named_error(self):
        missing = os.path.join(self.tmp.name, "zm_blackwing_botbrain.gsc")
        with self.assertRaises(B.BotBrainError) as cm:
            B.write_vo_table_checked(missing, {})
        self.assertIn("brain GSC not found", str(cm.exception))
        self.assertIn("gsc_bundle.py install", str(cm.exception))

    def test_write_vo_table_rewrites_block(self):
        gsc = os.path.join(self.tmp.name, "brain.gsc")
        with open(gsc, "w", encoding="utf-8") as fh:
            fh.write("before\n// BEGIN BWBB VO TABLE\nold\n// END BWBB VO TABLE\nafter\n")
        changed = B.write_vo_table_checked(gsc, {7: "abcdef0123456789"}, log=lambda *a: None)
        self.assertTrue(changed)
        text = open(gsc, encoding="utf-8").read()
        self.assertIn('level.bwbb_vo[7] = #"hash_abcdef0123456789";', text)
        self.assertIn("after", text)

    def test_write_vo_table_no_block_returns_false(self):
        gsc = os.path.join(self.tmp.name, "brain.gsc")
        with open(gsc, "w", encoding="utf-8") as fh:
            fh.write("no markers here\n")
        self.assertFalse(B.write_vo_table_checked(gsc, {}, log=lambda *a: None))

    def test_set_move_file_missing_source_is_named_error(self):
        with self.assertRaises(B.BotBrainError) as cm:
            B.set_move_file_checked(os.path.join(self.tmp.name, "missing.gsc"),
                                    os.path.join(self.tmp.name, "dest.gsc"), True)
        self.assertIn("move probe source not found", str(cm.exception))

    def test_set_move_file_off_is_noop(self):
        self.assertIsNone(B.set_move_file_checked(os.path.join(self.tmp.name, "missing.gsc"),
                                                   os.path.join(self.tmp.name, "dest.gsc"), False))

    def test_set_move_file_copies_when_present(self):
        src = os.path.join(self.tmp.name, "src.gsc")
        dst = os.path.join(self.tmp.name, "dst.gsc")
        with open(src, "w", encoding="utf-8") as fh:
            fh.write("// move probe\n")
        B.set_move_file_checked(src, dst, True, log=lambda *a: None)
        self.assertTrue(os.path.isfile(dst))


class RegistryTests(unittest.TestCase):
    def test_fixed_registry_jsons_parse(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for name in ("bot_brain_maker.json", "map_pick.json", "map_test_tools.json"):
            path = os.path.join(here, "registry", name)
            with open(path, encoding="utf-8") as fh:
                d = json.load(fh)
            self.assertEqual(d["id"], name[:-5])


if __name__ == "__main__":
    unittest.main(verbosity=2)
