"""Tests for powerup_maker.py (stdlib unittest only).

Covers: validation refusals (rate outside [0,1], non-summing pools, duplicate
ids, unknown stock ids, effects with no handler, ungrounded Star Wars drops),
the built-in catalogue against REAL repo data (fixtures transcribed/extracted
from the dev repo at HEAD b4b3578), BO7 emit contents (proven calls only, no
dropPowerup, no literal 0 in generated numeric code), BO3 emit (data-only, no
.gsc/.gdt), bo7-default byte-identical behaviour, and dry-run vs write.

Grounding: tests/fixtures/repo_powerup_values.json is a verbatim extract of
tools_src/data/gums/gums.json "powerup_values" at HEAD b4b3578, and
tests/fixtures/repo_drop_pools.json transcribes every drop pool the repo's GSC
defines (with file:line citations). If the repo ever names another stock
power-up, these tests fail until the catalogue is updated with a citation -
which is the point.

Run:  python3 -m unittest discover -s tests -v   (from the powerup_maker folder)
"""

import copy
import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import powerup_maker as pm  # noqa: E402
bw_target = pm.bw_target   # 12-01 merge: targets come from data\game_targets.json via powerup_maker

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures", "muse_makers")


def load_fixture(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as fh:
        return json.load(fh)


def fresh_table():
    return pm.load_table(pm.default_catalogue_path())


class CatalogueTests(unittest.TestCase):
    def test_builtin_table_validates_clean(self):
        table = fresh_table()
        warnings = pm.validate_table(table)
        self.assertEqual(warnings, [])

    def test_stock_ids_equal_repo_gums_enum(self):
        """The catalogue's stock set must equal gums.json powerup_values 1-10."""
        fixture = load_fixture("repo_powerup_values.json")
        repo_ids = {v for k, v in fixture["powerup_values"].items() if k != "0"}
        self.assertEqual(set(pm.PROVEN_STOCK_IDS), repo_ids)
        table = fresh_table()
        self.assertEqual({e["id"] for e in table["stock"]}, repo_ids)

    def test_every_repo_pool_id_is_in_catalogue(self):
        """Every id in every repo drop pool must be a catalogue stock id."""
        pools = load_fixture("repo_drop_pools.json")
        table = fresh_table()
        catalogue = {e["id"] for e in table["stock"]}
        for pool in pools["pools"]:
            for pid in pool["ids"]:
                self.assertIn(pid, catalogue, "%s in pool %s" % (pid, pool["name"]))
                self.assertIn(pid, pm.PROVEN_STOCK_IDS)

    def test_catalogue_covers_all_ten_repo_ids(self):
        pools = load_fixture("repo_drop_pools.json")
        union = {pid for pool in pools["pools"] for pid in pool["ids"]}
        self.assertEqual(union, set(pm.PROVEN_STOCK_IDS))

    def test_max_ammo_is_full_ammo_and_nuke_is_nuke(self):
        table = fresh_table()
        by_id = {e["id"]: e for e in table["stock"]}
        self.assertEqual(by_id["full_ammo"]["display"], "Max Ammo")
        self.assertEqual(by_id["nuke"]["display"], "Nuke")

    def test_star_wars_names_are_repo_grounded(self):
        """Every themed drop names its repo source; none is invented."""
        table = fresh_table()
        for entry in table["star_wars"]:
            self.assertTrue(entry["repo_name"].strip(), entry["id"])
            self.assertTrue(entry["repo_name_source"].strip(), entry["id"])
            self.assertTrue(entry["provenance"], entry["id"])
            # The themed drop only ever drops stock ids.
            for row in entry["stock_pool"]:
                self.assertIn(row["id"], pm.PROVEN_STOCK_IDS)

    def test_no_star_wars_id_is_claimed_stock(self):
        table = fresh_table()
        stock_ids = {e["id"] for e in table["stock"]}
        for entry in table["star_wars"]:
            self.assertNotIn(entry["id"], stock_ids)
            self.assertTrue(entry["id"].startswith("bw_"))

    def test_default_rates_sum_to_one(self):
        table = fresh_table()
        self.assertAlmostEqual(
            sum(e["default_rate"] for e in table["stock"]), 1.0, places=9
        )
        for entry in table["star_wars"]:
            self.assertAlmostEqual(
                sum(r["rate"] for r in entry["stock_pool"]), 1.0, places=9
            )

    def test_rebel_supply_pool_matches_repo_exactly(self):
        """The one proven themed drop: pool == bw_supply_drops (perks.gsc:307-311)."""
        table = fresh_table()
        entry = next(e for e in table["star_wars"] if e["id"] == "bw_rebel_supply")
        self.assertEqual(
            {r["id"] for r in entry["stock_pool"]},
            {"full_ammo", "insta_kill", "bonus_points_team", "full_armor", "nuke"},
        )


class ValidationTests(unittest.TestCase):
    def test_rate_above_one_refused(self):
        table = fresh_table()
        table["stock"][0]["default_rate"] = 1.2
        with self.assertRaises(pm.PowerupError) as ctx:
            pm.validate_table(table)
        self.assertIn("outside [0, 1]", str(ctx.exception))

    def test_rate_below_zero_refused(self):
        table = fresh_table()
        table["stock"][0]["default_rate"] = -0.05
        with self.assertRaises(pm.PowerupError) as ctx:
            pm.validate_table(table)
        self.assertIn("outside [0, 1]", str(ctx.exception))

    def test_rate_not_multiple_of_per_mille_refused(self):
        table = fresh_table()
        table["stock"][0]["default_rate"] = 0.2005
        table["stock"][1]["default_rate"] = 0.1595  # keep the sum at 1.0
        with self.assertRaises(pm.PowerupError) as ctx:
            pm.validate_table(table)
        self.assertIn("multiple of 0.001", str(ctx.exception))

    def test_pool_sum_not_one_refused(self):
        table = fresh_table()
        table["stock"][0]["default_rate"] = 0.19  # sum becomes 0.99
        with self.assertRaises(pm.PowerupError) as ctx:
            pm.validate_table(table)
        self.assertIn("sum to", str(ctx.exception))

    def test_themed_pool_sum_not_one_refused(self):
        table = fresh_table()
        entry = table["star_wars"][1]
        entry["stock_pool"][0]["rate"] = 0.5  # sum becomes 0.9
        with self.assertRaises(pm.PowerupError) as ctx:
            pm.validate_table(table)
        self.assertIn("sum to", str(ctx.exception))

    def test_duplicate_id_refused(self):
        table = fresh_table()
        table["star_wars"][0]["id"] = "nuke"
        with self.assertRaises(pm.PowerupError) as ctx:
            pm.validate_table(table)
        self.assertIn("duplicate", str(ctx.exception))

    def test_duplicate_stock_id_refused(self):
        table = fresh_table()
        table["stock"][1]["id"] = "full_ammo"
        with self.assertRaises(pm.PowerupError) as ctx:
            pm.validate_table(table)
        self.assertIn("duplicate", str(ctx.exception))

    def test_effect_with_no_handler_refused(self):
        table = fresh_table()
        table["stock"][0]["handler"] = "force_lightning_blast"
        with self.assertRaises(pm.PowerupError) as ctx:
            pm.validate_table(table)
        self.assertIn("no handler", str(ctx.exception))

    def test_empty_effect_refused(self):
        table = fresh_table()
        table["stock"][0]["effect"] = "   "
        with self.assertRaises(pm.PowerupError) as ctx:
            pm.validate_table(table)
        self.assertIn("effect", str(ctx.exception))

    def test_unproven_stock_id_refused(self):
        table = fresh_table()
        table["stock"][0]["id"] = "death_machine"
        table["stock"][0]["default_rate"] = 0.2  # keep rates valid
        with self.assertRaises(pm.PowerupError) as ctx:
            pm.validate_table(table)
        self.assertIn("not one of the 10 repo-proven", str(ctx.exception))

    def test_themed_drop_with_unknown_stock_pool_id_refused(self):
        table = fresh_table()
        table["star_wars"][0]["stock_pool"][0]["id"] = "death_machine"
        with self.assertRaises(pm.PowerupError) as ctx:
            pm.validate_table(table)
        self.assertIn("not a repo-proven stock", str(ctx.exception))

    def test_ungrounded_themed_drop_refused(self):
        table = fresh_table()
        table["star_wars"][0]["repo_name_source"] = ""
        with self.assertRaises(pm.PowerupError) as ctx:
            pm.validate_table(table)
        self.assertIn("repo_name_source", str(ctx.exception))

    def test_missing_provenance_refused(self):
        table = fresh_table()
        table["stock"][0]["provenance"] = []
        with self.assertRaises(pm.PowerupError) as ctx:
            pm.validate_table(table)
        self.assertIn("provenance", str(ctx.exception))

    def test_wrong_version_refused(self):
        table = fresh_table()
        table["version"] = 99
        with self.assertRaises(pm.PowerupError) as ctx:
            pm.validate_table(table)
        self.assertIn("version", str(ctx.exception))

    def test_all_problems_reported_at_once(self):
        table = fresh_table()
        table["stock"][0]["default_rate"] = 2.0
        table["stock"][1]["id"] = "full_ammo"
        with self.assertRaises(pm.PowerupError) as ctx:
            pm.validate_table(table)
        self.assertIn("outside [0, 1]", str(ctx.exception))
        self.assertIn("duplicate", str(ctx.exception))

    def test_load_missing_file_refused(self):
        with self.assertRaises(pm.PowerupError):
            pm.load_table("/nonexistent/powerups.json")

    def test_load_bad_json_refused(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            fh.write("{not json")
            path = fh.name
        try:
            with self.assertRaises(pm.PowerupError):
                pm.load_table(path)
        finally:
            os.unlink(path)


class TargetTests(unittest.TestCase):
    def test_default_target_is_bo7(self):
        self.assertEqual(bw_target.DEFAULT_TARGET, "bo7")

    def test_unknown_target_refused(self):
        with self.assertRaises(bw_target.UnknownTargetError):
            bw_target.validate_target("bo8")

    def test_bo7_emit_identical_with_and_without_flag(self):
        table = fresh_table()
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            pm.emit(table, "bo7", d1)
            pm.emit(table, bw_target.DEFAULT_TARGET, d2)
            for name in sorted(os.listdir(d1)):
                with open(os.path.join(d1, name), encoding="utf-8") as fh:
                    a = fh.read()
                with open(os.path.join(d2, name), encoding="utf-8") as fh:
                    b = fh.read()
                self.assertEqual(a, b, name)


class EmitBo7Tests(unittest.TestCase):
    def setUp(self):
        self.table = fresh_table()
        self.tmp = tempfile.TemporaryDirectory()
        self.report = pm.emit_bo7(self.table, self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_expected_files_written(self):
        self.assertEqual(
            sorted(os.listdir(self.tmp.name)),
            ["emit_report.json", "emit_report.md", "powerups.json",
             "zm_blackwing_powerups.gsc"],
        )

    def test_gsc_uses_only_the_proven_drop_call(self):
        gsc = open(os.path.join(self.tmp.name, "zm_blackwing_powerups.gsc"),
                   encoding="utf-8").read()
        self.assertIn('powerups::powerup_drop(', gsc)
        self.assertIn('#using scripts\\common\\powerups;', gsc)
        self.assertIn('#using scripts\\common\\callbacks;', gsc)
        self.assertIn('level callback::add(#"player_powerup"', gsc)
        self.assertIn('autoexec bw_pu_init()', gsc)
        # The unregistered shared function must never be CALLED. It is named
        # in a header comment (explaining why it is not used) - comments are
        # not code, so strip them before checking.
        code = "\n".join(
            line for line in gsc.splitlines()
            if not line.strip().startswith("//")
        )
        self.assertNotIn('dropPowerup', code)
        self.assertNotIn('callsharedfunc', code)

    def test_gsc_contains_all_stock_ids_and_themed_functions(self):
        gsc = open(os.path.join(self.tmp.name, "zm_blackwing_powerups.gsc"),
                   encoding="utf-8").read()
        for entry in self.table["stock"]:
            self.assertIn('"%s"' % entry["id"], gsc)
        for entry in self.table["star_wars"]:
            self.assertIn("bw_pu_drop_%s(" % entry["id"], gsc)

    def test_gsc_has_no_literal_zero_in_code(self):
        """Repo GSC convention: no literal 0 - int("0") instead (GetZero).

        Exception, and the reason the test allows it: the proven drop call
        itself is ``origin + (0, 0, 40)`` (perks.gsc:2391 and every other
        powerup_drop call site in the repo), so that vector literal is
        repo-proven usage, not a GetZero risk. Anything else bare-0 is refused.
        """
        gsc = open(os.path.join(self.tmp.name, "zm_blackwing_powerups.gsc"),
                   encoding="utf-8").read()
        for line in gsc.splitlines():
            stripped = line.strip()
            if stripped.startswith("//") or not stripped:
                continue
            # A bare 0 outside a string literal / comment is a GetZero risk.
            code = re.sub(r'"[^"]*"', '""', line)
            code = code.split("//")[0]
            code = code.replace("(0, 0, 40)", "(VEC)")
            self.assertNotRegex(code, r"(?<![\w.])0(?![\w.])", "line: %r" % line)
        self.assertIn('int("0")', gsc)

    def test_gsc_cumulative_weights_sum_to_1000(self):
        gsc = open(os.path.join(self.tmp.name, "zm_blackwing_powerups.gsc"),
                   encoding="utf-8").read()
        cums = [int(v) for v in re.findall(
            r"level\.bw_pu_cum\[level\.bw_pu_cum\.size\] = (\d+);", gsc)]
        self.assertEqual(len(cums), len(self.table["stock"]))
        self.assertEqual(cums[-1], 1000)
        self.assertEqual(cums, sorted(cums))

    def test_powerups_json_round_trips_and_validates(self):
        with open(os.path.join(self.tmp.name, "powerups.json"), encoding="utf-8") as fh:
            back = json.load(fh)
        self.assertEqual(back["stock"], self.table["stock"])
        self.assertEqual(pm.validate_table(back), [])

    def test_report_names_the_drop_path(self):
        report = json.load(open(os.path.join(self.tmp.name, "emit_report.json"),
                                encoding="utf-8"))
        self.assertEqual(report["target"], "bo7")
        self.assertEqual(report["stock_ids"], [e["id"] for e in self.table["stock"]])
        self.assertIn("powerups::powerup_drop", " ".join(report["notes"]))


class EmitBo3Tests(unittest.TestCase):
    def setUp(self):
        self.table = fresh_table()
        self.tmp = tempfile.TemporaryDirectory()
        self.report = pm.emit_bo3(self.table, self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_gsc_or_gdt_emitted(self):
        names = os.listdir(self.tmp.name)
        self.assertEqual(
            sorted(names),
            ["BO3_NOTES.md", "emit_report.json", "emit_report.md",
             "powerups.json", "powerups_bo3_reference.txt"],
        )
        for name in names:
            self.assertFalse(name.endswith(".gsc"), name)
            self.assertFalse(name.endswith(".gdt"), name)
            self.assertFalse(name.endswith(".csc"), name)

    def test_bo3_notes_say_format_unproven(self):
        notes = open(os.path.join(self.tmp.name, "BO3_NOTES.md"),
                     encoding="utf-8").read()
        self.assertIn("no BO3 power-up format is proven",
                      notes.replace("\n", " "))
        self.assertIn("export_to_bo3.py", notes)
        self.assertIn("colorMap", notes)

    def test_bo3_reference_is_data_only(self):
        ref = open(os.path.join(self.tmp.name, "powerups_bo3_reference.txt"),
                   encoding="utf-8").read()
        self.assertIn("DATA ONLY", ref)
        for entry in self.table["stock"]:
            self.assertIn(entry["id"], ref)


class DryRunTests(unittest.TestCase):
    def test_dry_run_writes_nothing(self):
        table = fresh_table()
        with tempfile.TemporaryDirectory() as tmp:
            pm.emit_bo7(table, None)
            pm.emit_bo3(table, None)
            self.assertEqual(os.listdir(tmp), [])

    def test_cli_emit_dry_run_reports_files(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = pm.main(["emit", "--target", "bo7"])
        self.assertEqual(rc, 0)
        self.assertIn("dry run", buf.getvalue())
        self.assertIn("zm_blackwing_powerups.gsc", buf.getvalue())

    def test_cli_validate_ok(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = pm.main(["validate"])
        self.assertEqual(rc, 0)
        self.assertIn("OK", buf.getvalue())

    def test_cli_list_shows_max_ammo_nuke_and_star_wars(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = pm.main(["list"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("Max Ammo", out)
        self.assertIn("Nuke", out)
        self.assertIn("Rebel Supply Drop", out)
        self.assertIn("Force Push", out)
        self.assertIn("Sith Lightning", out)
        self.assertIn("Jedi Reflex", out)

    def test_cli_bad_table_exits_2(self):
        table = fresh_table()
        table["stock"][0]["default_rate"] = 5.0
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump(table, fh)
            path = fh.name
        try:
            err = io.StringIO()
            with redirect_stderr(err):
                rc = pm.main(["--in", path, "validate"])
            self.assertEqual(rc, 2)
            self.assertIn("outside [0, 1]", err.getvalue())
        finally:
            os.unlink(path)

    def test_cli_unknown_target_exits_2(self):
        err = io.StringIO()
        with redirect_stderr(err):
            rc = pm.main(["emit", "--target", "bo9"])
        self.assertEqual(rc, 2)
        self.assertIn("unknown target", err.getvalue())


class SyntheticTableTests(unittest.TestCase):
    """A from-scratch synthetic table exercises the same rules as the real one."""

    def _synthetic(self):
        return {
            "version": 1,
            "stock": [
                {"id": "full_ammo", "display": "Max Ammo", "effect": "Refill.",
                 "handler": "stock", "default_rate": 0.7,
                 "provenance": ["synthetic test"]},
                {"id": "nuke", "display": "Nuke", "effect": "Boom.",
                 "handler": "stock", "default_rate": 0.3,
                 "provenance": ["synthetic test"]},
            ],
            "star_wars": [
                {"id": "bw_test_drop", "display": "Test Drop",
                 "effect": "Themed test drop.", "handler": "stock_plus_announce",
                 "repo_name": "Test", "repo_name_source": "synthetic test",
                 "provenance": ["synthetic test"],
                 "stock_pool": [{"id": "nuke", "rate": 1.0}]},
            ],
        }

    def test_synthetic_table_validates_and_emits(self):
        table = self._synthetic()
        self.assertEqual(pm.validate_table(table), [])
        with tempfile.TemporaryDirectory() as tmp:
            pm.emit_bo7(table, tmp)
            gsc = open(os.path.join(tmp, "zm_blackwing_powerups.gsc"),
                       encoding="utf-8").read()
            self.assertIn("bw_pu_drop_bw_test_drop(", gsc)
            self.assertIn('"nuke"', gsc)


class MergeFixTests(unittest.TestCase):
    """12-01 merge (main PC): game_targets, sub-parser --target, stale pick, stage + real acts compile."""

    def test_top_level_target_survives_subcommand(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = pm.main(["--target", "bo3", "emit"])
        self.assertEqual(rc, 0, err.getvalue())
        self.assertIn("target bo3", out.getvalue())

    def test_blocked_game_refused(self):
        for bad in ("bo6", "waw"):
            with self.assertRaises(bw_target.UnknownTargetError, msg=bad):
                bw_target.validate_target(bad)

    def test_table_lives_in_data(self):
        self.assertTrue(pm.default_catalogue_path().endswith(os.path.join("data", "powerups", "powerups.json")))

    def test_themed_drop_resets_pick(self):
        gsc = pm.build_gsc(pm.load_table())
        fns = re.findall(r"^(bw_pu_drop_bw_\w+)\(origin\)", gsc, re.M)
        self.assertEqual(len(fns), 4)
        for fn in fns:
            body = gsc.split(fn + "(origin)", 1)[1].split("\n}\n", 1)[0]
            self.assertIn("level.bw_pu_pick = undefined;", body, fn)

    def test_no_literal_zero_outside_drop_offset(self):
        gsc = pm.build_gsc(pm.load_table()).replace("(0, 0, 40)", "")
        code = "\n".join(ln for ln in gsc.splitlines() if not ln.lstrip().startswith("//"))
        self.assertNotRegex(code, r"(?<![\w\".\d])0(?![\w\".\d])")

    def test_stage_compiles_getzero_0(self):
        with tempfile.TemporaryDirectory() as d:
            r = pm.stage_bo7(pm.load_table(), d, pool=False, log=lambda *_a: None)
            self.assertTrue(os.path.isfile(os.path.join(d, "INSTALL.txt")))
            if r["compile"]["ok"] is None:
                self.skipTest("acts.exe not on this PC")
            self.assertTrue(r["compile"]["ok"], r["compile"]["log"])
            self.assertEqual(r["compile"]["getzero"], 0)


if __name__ == "__main__":
    unittest.main()
