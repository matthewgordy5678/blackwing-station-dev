"""Tests for f7_menu_install.py (stdlib only, synthetic kronos trees + the real
repo-main menu file as a fixture). Run: python3 tests/test_f7_menu_install.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import f7_menu_install as F  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "blackwing_menu_post_repo_main.lua")

# The 11-entry staged menu, as reported live today: repo-main's 3 entries plus
# the other 8 KNOWN maps with the playlist ids the staged file is assumed to
# carry (ids other than 300/304/308 are illustrative - the tests only assert
# filtering by title, never that an id is correct).
STAGED_11 = [
    (1000000300, "Blackwing Station"),
    (1000000304, "Mustafar"),
    (1000000308, "Harvest Feast"),
    (1000000312, "Naboo Jedi Temple"),
    (1000000313, "Tantive IV"),
    (1000000314, "The Giant (Ashes)"),
    (1000000315, "The Giant (Kowakujo)"),
    (1000000316, "The Giant (Ashes Farm, Survival)"),
    (1000000317, "Harvest Feast Castle (Survival)"),
    (1000000318, "Kino der Toten"),
    (1000000319, "Origins"),
]

PACKS_11 = [
    {"key": "imp_blackwing_ashes_v2", "title": "Blackwing Station", "bo7map": "zm_sat_firefly"},
    {"key": "imp_mustafar_m_lf_v2", "title": "Mustafar", "bo7map": "zm_sat_hornet"},
    {"key": "imp_harvest_lf_v2", "title": "Harvest Feast", "bo7map": "zm_sat_firefly"},
    {"key": "imp_naboo_temple_v2", "title": "Naboo Jedi Temple", "bo7map": "zm_sat_mantis"},
    {"key": "imp_tantive_lf_v2", "title": "Tantive IV", "bo7map": "zm_sat_mantis"},
    {"key": "imp_giant_fb_lf", "title": "The Giant (Ashes)", "bo7map": "zm_sat_firefly"},
    {"key": "imp_giant_kowa_v2", "title": "The Giant (Kowakujo)", "bo7map": "zm_sat_hornet"},
    {"key": "imp_giant_farm", "title": "The Giant (Ashes Farm, Survival)", "bo7map": "zm_sat_firefly"},
    {"key": "imp_harvest_castle", "title": "Harvest Feast Castle (Survival)", "bo7map": "zm_sat_hornet"},
    {"key": "imp_kino_v2", "title": "Kino der Toten", "bo7map": "zm_sat_ruby"},
    {"key": "imp_origins_v2", "title": "Origins", "bo7map": "zm_sat_locust"},
]


def make_staged(entries, base=None):
    text = open(base or FIXTURE, encoding="utf-8").read()
    old, _span = F.parse_our_maps(text)
    s, e = _span
    lines = ["    { %d, \"%s\" }," % (i, t) for i, t in entries]
    table = "  local OUR_MAPS = {\n" + "\n".join(lines) + "\n  }"
    return text[:s] + table + text[e:]


def make_tree(packs, live=True, picked=None):
    """A synthetic kronos root + staging root. Returns (tmpdir, kronos, staging)."""
    tmp = tempfile.mkdtemp(prefix="f7test_")
    kronos = os.path.join(tmp, "kronos")
    staging = os.path.join(tmp, "staging")
    bundle_dir = os.path.join(kronos if live else staging, "mods",
                              "blackwing_import_maps_v2")
    os.makedirs(os.path.join(bundle_dir, "scripts"))
    with open(os.path.join(bundle_dir, "bundle.json"), "w", encoding="utf-8") as f:
        json.dump({"packs": packs}, f)
    values = {}
    for p in packs:
        values[p["key"] + "_run"] = 1 if p["key"] == picked else 0
        values[p["key"] + "_selftest"] = 0
    os.makedirs(os.path.join(kronos, "geo_imp_cfg"))
    with open(os.path.join(kronos, "geo_imp_cfg", "settings.json"), "w", encoding="utf-8") as f:
        json.dump({"values": values}, f)
    os.makedirs(os.path.join(staging, "lua_v2"))
    return tmp, kronos, staging


class TestParse(unittest.TestCase):
    def test_repo_main_parses(self):
        with open(FIXTURE, encoding="utf-8") as f:
            text = f.read()
        entries, _span = F.parse_our_maps(text)
        self.assertEqual([(e["id"], e["title"]) for e in entries], [
            (1000000300, "Blackwing Station: Outbreak"),
            (1000000304, "Battlefront: Mustafar"),
            (1000000308, "Harvest Feast (1621)"),
        ])

    def test_no_table_raises(self):
        with self.assertRaises(F.F7MenuError):
            F.parse_our_maps("-- no menu here\n")

    def test_marker_absent_on_repo_main(self):
        with open(FIXTURE, encoding="utf-8") as f:
            text = f.read()
        self.assertIsNone(F.find_marker(text))


class TestGenerate(unittest.TestCase):
    def setUp(self):
        self.tmp = None

    def tearDown(self):
        if self.tmp:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def test_eleven_to_one(self):
        """One-map-at-a-time flow: bundle has 1 pack, staged menu has 11 -> 1."""
        self.tmp, kronos, staging = make_tree(PACKS_11[:1])
        staged = make_staged(STAGED_11)
        new, keep, missing, sentinel = F.generate_menu(
            staged, PACKS_11[:1], "blackwing_import_maps_v2", False, kronos, log=lambda *a: None)
        self.assertFalse(sentinel)
        self.assertEqual([(k["id"], k["title"]) for k in keep], [(1000000300, "Blackwing Station")])
        self.assertEqual(missing, [])
        self.assertIn(F.MARKER, new)
        # Everything except the OUR_MAPS block is untouched.
        old_entries, (s, e) = F.parse_our_maps(staged)
        self.assertEqual(new[:new.find("-- " + F.MARKER)],
                         staged[:s])
        # Clamp + load-time log line are present, pick logic untouched.
        self.assertIn('log("F7 Our Maps installed-only v1: " .. #OUR_MAPS .. " map(s)")', new)
        self.assertIn("if (M.mapIdx or 1) > #OUR_MAPS then M.mapIdx = 1 end", new)
        self.assertIn("pcall(doPl, OUR_MAPS[M.mapIdx][1])", new)

    def test_three_to_two_repo_main(self):
        """Repo-main staged file (3 entries), bundle has 2 of them -> exactly 2."""
        self.tmp, kronos, staging = make_tree(PACKS_11[:1] + PACKS_11[2:3])
        staged = open(FIXTURE, encoding="utf-8").read()
        new, keep, _m, sentinel = F.generate_menu(
            staged, PACKS_11[:1] + PACKS_11[2:3], "blackwing_import_maps_v2",
            False, kronos, log=lambda *a: None)
        self.assertFalse(sentinel)
        self.assertEqual([k["title"] for k in keep],
                         ["Blackwing Station: Outbreak", "Harvest Feast (1621)"])
        self.assertNotIn("Mustafar", new.split("local OUR_MAPS")[1].split("}")[0])

    def test_repo_main_titles_match_with_other_ids(self):
        """Repo-main titles under different playlist ids still match (aliases)."""
        self.tmp, kronos, staging = make_tree(PACKS_11[:3])
        staged = make_staged([(1000000318, "Blackwing Station: Outbreak"),
                              (1000000319, "Battlefront: Mustafar"),
                              (1000000320, "Harvest Feast (1621)")])
        new, keep, _m, sentinel = F.generate_menu(
            staged, PACKS_11[:3], "blackwing_import_maps_v2", False, kronos,
            log=lambda *a: None)
        self.assertFalse(sentinel)
        self.assertEqual(len(keep), 3)

    def test_giant_variants_do_not_cross_match(self):
        """'The Giant (Ashes)' must not match 'The Giant (Ashes Farm, Survival)'."""
        self.tmp, kronos, staging = make_tree([PACKS_11[7]])  # imp_giant_farm only
        staged = make_staged([(1000000314, "The Giant (Ashes)")])
        _new, keep, _m, sentinel = F.generate_menu(
            staged, [PACKS_11[7]], "blackwing_import_maps_v2", False, kronos,
            log=lambda *a: None)
        self.assertTrue(sentinel)
        self.assertEqual(keep, [{"id": 0, "title": "No imported map installed"}])

    def test_picked_only(self):
        self.tmp, kronos, staging = make_tree(PACKS_11[:3], picked="imp_mustafar_m_lf_v2")
        new, keep, _m, _s = F.generate_menu(
            make_staged(STAGED_11), PACKS_11[:3], "blackwing_import_maps_v2",
            True, kronos, log=lambda *a: None)
        self.assertEqual([k["title"] for k in keep], ["Mustafar"])

    def test_picked_only_none_on_refuses(self):
        self.tmp, kronos, staging = make_tree(PACKS_11[:3], picked=None)
        with self.assertRaises(F.F7MenuError):
            F.generate_menu(make_staged(STAGED_11), PACKS_11[:3],
                            "blackwing_import_maps_v2", True, kronos, log=lambda *a: None)

    def test_no_bundle_match_sentinel(self):
        """Bundle packs none of which are in the staged menu -> sentinel + guard."""
        self.tmp, kronos, staging = make_tree(
            [{"key": "imp_death_star_v2", "title": "Death Star", "bo7map": "zm_sat_ruby"}])
        new, keep, _m, sentinel = F.generate_menu(
            make_staged(STAGED_11),
            [{"key": "imp_death_star_v2", "title": "Death Star", "bo7map": "zm_sat_ruby"}],
            "blackwing_import_maps_v2", False, kronos, log=lambda *a: None)
        self.assertTrue(sentinel)
        self.assertEqual(keep, [{"id": 0, "title": "No imported map installed"}])
        self.assertIn('if OUR_MAPS[M.mapIdx][1] == 0 then setStatus("No imported map installed',
                      new)
        # Guard sits inside act(), before the playlist call.
        self.assertLess(new.find("No imported map installed -- install"),
                        new.find("pcall(doPl, OUR_MAPS[M.mapIdx][1])"))

    def test_sentinel_guard_anchor_missing_refuses(self):
        self.tmp, kronos, staging = make_tree(
            [{"key": "imp_death_star_v2", "title": "Death Star", "bo7map": "zm_sat_ruby"}])
        staged = make_staged(STAGED_11).replace('label = "Our Maps', 'label = "Maps')
        with self.assertRaises(F.F7MenuError):
            F.generate_menu(staged,
                            [{"key": "imp_death_star_v2", "title": "Death Star", "bo7map": "zm_sat_ruby"}],
                            "blackwing_import_maps_v2", False, kronos, log=lambda *a: None)

    def test_missing_pack_reported_not_invented(self):
        """Installed pack with no staged entry is reported and never invented."""
        self.tmp, kronos, staging = make_tree(PACKS_11[:3] + [
            {"key": "imp_death_star_v2", "title": "Death Star", "bo7map": "zm_sat_locust"}])
        logs = []
        new, keep, missing, _s = F.generate_menu(
            make_staged(STAGED_11), PACKS_11[:3] + [
                {"key": "imp_death_star_v2", "title": "Death Star", "bo7map": "zm_sat_locust"}],
            "blackwing_import_maps_v2", False, kronos, log=logs.append)
        self.assertEqual([m["key"] for m in missing], ["imp_death_star_v2"])
        self.assertNotIn("Death Star", new.split("local OUR_MAPS")[1].split("}")[0])
        self.assertTrue(any("Death Star" in l for l in logs))


class TestCheckInstall(unittest.TestCase):
    def setUp(self):
        self.tmp = None

    def tearDown(self):
        if self.tmp:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def _run_cli(self, *argv):
        return subprocess.run([sys.executable, os.path.join(ROOT, "f7_menu_install.py")] + list(argv),
                              capture_output=True, text=True)

    def test_check_dead_pick_and_install_roundtrip(self):
        self.tmp, kronos, staging = make_tree(PACKS_11[:1])
        live = os.path.join(kronos, "mods", "blackwing_menu", "lua")
        os.makedirs(live)
        live_path = os.path.join(live, "blackwing_menu_post.lua")
        staged_path = os.path.join(staging, "lua_v2", "blackwing_menu_post.lua")
        # Live = full 11-entry menu; staged = same 11-entry menu.
        with open(live_path, "w", encoding="utf-8") as f:
            f.write(make_staged(STAGED_11))
        with open(staged_path, "w", encoding="utf-8") as f:
            f.write(make_staged(STAGED_11))
        args = ["--kronos", kronos, "--staging", staging]
        r = self._run_cli(*(args + ["check"]))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("DEAD PICK", r.stdout)
        # Generate + install, then check is clean.
        r = self._run_cli(*(args + ["generate"]))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        gen = os.path.join(staging, "lua_v2", "blackwing_menu_post.installed-only.lua")
        self.assertTrue(os.path.isfile(gen))
        r = self._run_cli(*(args + ["install", "--generated", gen,
                                    "--backup-dir", os.path.join(self.tmp, "backups")]))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("lists 1 map(s): Blackwing Station", r.stdout)
        r = self._run_cli(*(args + ["check"]))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("CHECK OK", r.stdout)
        # Backup holds the old 11-entry menu.
        backs = []
        for _root, _dirs, files in os.walk(os.path.join(self.tmp, "backups")):
            backs += files
        self.assertIn("blackwing_menu_post.lua", backs)

    def test_check_no_bundle(self):
        self.tmp = tempfile.mkdtemp(prefix="f7test_")
        kronos = os.path.join(self.tmp, "kronos")
        staging = os.path.join(self.tmp, "staging")
        os.makedirs(os.path.join(kronos, "mods"))
        os.makedirs(os.path.join(staging, "lua_v2"))
        r = self._run_cli("--kronos", kronos, "--staging", staging, "check")
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("no imported-maps bundle", r.stdout)

    def test_install_refuses_unmarked_file(self):
        self.tmp, kronos, staging = make_tree(PACKS_11[:1])
        live = os.path.join(kronos, "mods", "blackwing_menu", "lua")
        os.makedirs(live)
        live_path = os.path.join(live, "blackwing_menu_post.lua")
        with open(live_path, "w", encoding="utf-8") as f:
            f.write(make_staged(STAGED_11))
        unmarked = os.path.join(self.tmp, "plain.lua")
        with open(unmarked, "w", encoding="utf-8") as f:
            f.write(make_staged(STAGED_11))
        r = self._run_cli("--kronos", kronos, "--staging", staging,
                          "install", "--generated", unmarked,
                          "--backup-dir", os.path.join(self.tmp, "backups"))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("no installed-only marker", r.stdout)
        # Live file untouched (still 11 entries).
        entries, _s = F.parse_our_maps(open(live_path, encoding="utf-8").read())
        self.assertEqual(len(entries), 11)


if __name__ == "__main__":
    unittest.main(verbosity=2)
