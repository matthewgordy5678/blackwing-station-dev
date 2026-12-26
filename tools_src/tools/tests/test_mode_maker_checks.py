"""Mode Maker upgrade tests (12-25). No window, no game: everything is written in temporary folders.

    py -3.12 tools\\tests\\test_mode_maker_checks.py [-v]

Every mode in modes.json, every wizard template, the checks with field / why / fix, one-click fixes, the match simulator, Extinction, the
changes shown before a write, the Black Ops III export and the test switch guard for releases.
"""
import copy, json, os, re, shutil, sys, tempfile, unittest, importlib
from pathlib import Path
from unittest.mock import patch
TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
SB = tempfile.mkdtemp(prefix="bw_mm_checks_")
os.makedirs(os.path.join(SB, "kronos"))
import bw_paths  # noqa: E402
REAL = bw_paths.kronos()
import mode_blocks as K, mode_build as MB, mode_checks as MC, mode_diff as MD, mode_sim as SIM, mode_extinction as X  # noqa: E402
import modetest_switch as SW  # noqa: E402


def tearDownModule():
    shutil.rmtree(SB, ignore_errors=True)


def err(ps):
    return [p for p in ps if p[0] == "ERROR"]


class Modes(unittest.TestCase):
    def setUp(self):
        self.d = MB.load_data()

    def mode(self, **rules):
        m = MB.new_mode(self.d, "custom", "Test Mode")
        m["rules"].update(rules)
        self.d["modes"].append(m)
        return m, [p for p in MB.validate(self.d) if p[1] == m["id"]]

    def test_every_saved_mode_and_rule_set_passes(self):
        self.assertEqual(err(MB.validate(self.d)), [])
        self.assertEqual(err(K.validate_all(K.load_rulesets())), [])

    def test_menu_ids_and_reserved_ranges(self):
        expected = dict(zip(("outbreak", "gungame", "sith", "sandbox", "classic", "directed",
                             "lockdown", "holocron", "hunt", "extinction"),
                            (400, 424, 448, 472, 600, 624, 648, 672, 696, 720)))
        rows, plain, _ = MB.lua_tables(MB.gen_block(self.d))
        self.assertEqual(dict(plain)["bw_ext"], "0")
        for row in rows:
            mid = row["ref"].removeprefix("bw_zm_category_")
            if mid in expected:
                self.assertEqual(row["base"], 1000000000 + expected.pop(mid))
        self.assertFalse(expected)
        self.assertEqual(MB.free_block(self.d), 1000000744)
        taken = set()
        for base in MB.ROW_BLOCKS:
            ids = set(range(base, base + 24))
            self.assertTrue(ids.isdisjoint(taken))
            self.assertTrue(ids <= set(range(1000000400, 1000000500)) or ids <= set(range(1000000600, 1000001000)))
            taken.update(ids)
        self.assertIsNone(MB.free_block({"modes": [{"row_base": b} for b in MB.ROW_BLOCKS]}))

    def test_old_slots_migrate_without_rewriting_the_opened_file(self):
        p = Path(SB, "legacy.json")
        modes = [{"id": name, "row_base": 1000000000 + slot} for name, slot in
                 (("hunt", 680), ("extinction", 720), ("extra", 480), ("classic", 600), ("sith", 440))]
        original = json.dumps({"modes": modes})
        p.write_text(original, encoding="utf-8")
        loaded = MB.load_data(p)
        self.assertEqual([m["row_base"] - 1000000000 for m in loaded["modes"]], [696, 720, 400, 600, 448])
        self.assertEqual(p.read_text(encoding="utf-8"), original)
        p.write_text(json.dumps(loaded), encoding="utf-8")
        self.assertEqual(MB.load_data(p), loaded)

    def test_every_wizard_template_and_copy_passes(self):
        rows = MB.check_templates(self.d)
        self.assertEqual(len(rows), len(MB.WIZARD_TEMPLATES) + len(self.d["modes"]))
        for key, m, rs, probs in rows:
            self.assertEqual(err(probs), [], key)

    def test_a_problem_names_field_why_fix_and_can_repair(self):
        m, ps = self.mode(bw_p2_maxz="2")
        p = err(ps)[0]
        self.assertEqual(p.field, "bw_p2_maxz")
        self.assertTrue(p.why and p.fix)
        self.assertTrue(MB.repair(self.d, p))
        self.assertEqual(err([p for p in MB.validate(self.d) if p[1] == m["id"]]), [])

    def test_what_the_scripts_ignore_is_refused(self):
        for rules in ({"bw_relic_slow": "1"}, {"bw_p2_ending": "1"}, {"bw_bf_teams": "2"}, {"bw_knife_only": "1", "bw_gungame": "1"},
                      {"bw_speed": "1e0"}, {"bw_speed": "nan"}, {"bw_rs_mode": "no_such_set"}, {"bw_no_such_rule": "1"}):
            d = self.d
            self.d = copy.deepcopy(d)
            self.assertTrue(err(self.mode(**rules)[1]), rules)
            self.d = d

    def test_names_texts_pictures(self):
        for k, v in (("name", "x" * 40), ("description", "short"), ("description", "y" * 230), ("image", "no_such_picture")):
            d = copy.deepcopy(self.d)
            d["modes"][0][k] = v
            ps = [p for p in err(MB.validate(d)) if p.field == k]
            self.assertTrue(ps and ps[0].fix, k)
        p = os.path.join(SB, "broken.png")
        Path(p).write_bytes(b"not a picture")
        self.assertTrue(err(MC.check_picture("m", "broken", {"broken": p})))


class Rules(unittest.TestCase):
    def setUp(self):
        self.rs = K.bullet_bank()

    def probs(self):
        return err(K.validate_ruleset(self.rs))

    def test_frozen_points_lose_rule(self):
        self.rs["blocks"]["economy"].update(on=False)
        self.assertTrue(any(p.field == "lose" for p in self.probs()))
        self.assertTrue(K.preview(self.rs, 5)[-1]["down"])

    def test_unpayable_item(self):
        self.rs["blocks"]["shop"]["items"][0]["price"] = 999999
        self.assertTrue(any("nobody can hold" in p.why for p in self.probs()))

    def test_price_too_big_for_the_game(self):
        self.rs["blocks"]["shop"]["items"][0].update(price=1000000, grow=900, max=20)
        self.assertTrue(any("negative" in p.why for p in self.probs()))

    def test_text_where_a_number_belongs_does_not_crash(self):
        self.rs["blocks"]["waves"]["every"] = "abc"
        self.assertTrue(any(p.field == "every" for p in self.probs()))


class Match(unittest.TestCase):
    def test_upgrades_add_up_and_the_cap_holds(self):
        rows = K.preview(K.bullet_bank(), 25)
        self.assertGreater(rows[-1]["damage_x"], rows[0]["damage_x"])
        for r in rows:
            self.assertTrue(not r["cap"] or r["balance"] <= r["cap"], r)
        self.assertEqual([r["round"] for r in rows if r["wave"]], [5, 10, 15, 20, 25])

    def test_win_ends_the_match(self):
        rs = K.new_ruleset("goal", "Goal")
        rs["card"]["rules"] = {"bw_p2_goal": "4", "bw_p2_ending": "1"}
        rows = K.preview(rs, 30)
        self.assertEqual((rows[-1]["round"], rows[-1]["won"]), (20, True))
        self.assertTrue(K.preview_summary(rs, rows)[0].startswith("WIN"))

    def test_running_dry_in_a_wave_is_a_loss(self):
        rs = K.bullet_bank()
        rs["blocks"]["economy"].update(start=1, per_kill=0, per_kill_round=0, per_headshot=0, per_round=1, round_grow=0)
        rs["blocks"]["pick3"]["on"] = rs["blocks"]["meta"]["on"] = False
        self.assertTrue(any(r["down"] for r in K.preview(rs, 10)))

    def test_damage_percent_is_added_like_in_the_script(self):
        self.assertEqual((SIM.hit(100, 100), SIM.hit(100, 145), SIM.hit(3, 10)), (100, 145, 1))


class Extinction(unittest.TestCase):
    def setUp(self):
        self.rs = K.template_ruleset("extinction", "extinction", "Extinction")
        self.b = self.rs["blocks"]["extinction"]

    def test_passes_but_can_not_ship_before_its_script_is_ready(self):
        self.assertEqual(err(K.validate_ruleset(self.rs)), [])
        self.rs["ship"] = True
        self.assertEqual(bool(err(K.validate_ruleset(self.rs))), not K.EXT_READY)

    def test_every_relic_is_20_percent(self):
        for n in range(len(X.RELICS) + 1):
            self.b["relics"] = [r["id"] for r in X.RELICS[:n]]
            self.assertAlmostEqual(K.preview(self.rs)[0]["mult"], 1 + 0.2 * n)
        self.assertEqual(K.ext_rules(self.rs)["bw_ext_relics"], "1023")

    def test_bad_settings_are_named(self):
        for k, v in (("difficulty", "insane"), ("extraction_s", 1), ("boss_cryptid", "cow"), ("relics", ["x"]), ("map_profile", "moon")):
            rs = copy.deepcopy(self.rs)
            rs["blocks"]["extinction"][k] = v
            self.assertTrue(any(p.field == k for p in err(K.validate_ruleset(rs))), k)
        self.b["skill_levels"] = {"class": 5}
        self.assertTrue(err(K.validate_ruleset(self.rs)))

    def test_not_beside_other_blocks(self):
        self.rs["blocks"]["shop"] = K.bullet_bank()["blocks"]["shop"]
        self.assertTrue(any("beside it" in p[2] for p in err(K.validate_ruleset(self.rs))))

    def test_card_sets_the_contract_dvars_and_they_are_known(self):
        d, _u = K.merged_modes(MB.load_data(), {"rulesets": [self.rs]})
        r = d["modes"][-1]["rules"]
        self.assertEqual((r["bw_rs_mode"], r["bw_ext"], r["bw_ext_load"]), ("extinction", "1", "1-0-1-1-2-4-1"))
        self.assertEqual(err(MB.validate(d, rulesets={"extinction": True})), [])

    def test_staged_settings_refresh_existing_card_only(self):
        data = MB.load_data()
        original = copy.deepcopy(data)
        self.b.update(difficulty="hardcore", chaos_mode=True, relics=[X.RELICS[0]["id"]])
        staged, _ = K.merged_modes(data, {"rulesets": [self.rs]})
        cards = [m for m in staged["modes"] if m["id"] == "extinction"]
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["row_base"], 1000000720)
        rules = cards[0]["rules"]
        self.assertEqual((rules["bw_ext_diff"], rules["bw_ext_chaos"], rules["bw_ext_relics"]), ("3", "1", "1"))
        self.assertEqual(data, original)
        self.assertEqual(K.merged_modes(data, {"rulesets": [self.rs]}, ship_only=True), (original, []))

    def test_switched_off_extinction_leaves_the_saved_card(self):
        rs = copy.deepcopy(self.rs)
        rs["blocks"][K.EXT_BLOCK]["on"] = False
        staged, _ = K.merged_modes(MB.load_data(), {"rulesets": [rs]})
        rules = next(m for m in staged["modes"] if m["id"] == "extinction")["rules"]
        self.assertEqual([k for k in rules if k.startswith("bw_ext")], [])
        self.assertEqual(rules["bw_rs_mode"], "extinction")

    def test_script_of_a_switched_off_mod_does_not_count(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(SW.extinction_script(root)); p.parent.mkdir(parents=True); p.write_bytes(b"x")
            self.assertTrue(SW.has_extinction_script(root))
            for text, want in (('{"enabled": {"bw_extinction_mode": false}}', False), ('{"enabled": {"bw_extinction_mode": true}}', True),
                               ('{"enabled": {}}', True), ("broken", False)):
                Path(root, "mods.json").write_text(text, encoding="utf-8")
                self.assertEqual(SW.has_extinction_script(root), want, text)

    def test_stage_keeps_the_draft_out_of_the_menu(self):
        """up to the script checks, which need the shared compiler"""
        for there in (False, True):
            with tempfile.TemporaryDirectory() as out, patch.object(SW, "has_extinction_script", return_value=there), \
                    patch.object(MB, "check_lua"), patch.object(MB, "check_gsc"), \
                    patch.object(MB, "gen_block", wraps=MB.gen_block) as made:
                res = K.stage(out_root=out, log=lambda *_: None)
                menu = [m["id"] for m in made.call_args[0][0]["modes"]]
                self.assertEqual("extinction" in menu, there)
                saved = json.loads(Path(res["dir"], "data", "modes.json").read_text(encoding="utf-8"))
                self.assertIn("extinction", [m["id"] for m in saved["modes"]])

    def test_maps(self):
        any_map = X.resolve_map("zm_theater", "generic_fallback")
        self.assertTrue(any_map)
        town = X.resolve_map("mp_alien_town", "ghosts_native")
        print("\n  mp_alien_town strict:", {k: town.get(k) for k in ("ok", "tier", "error", "errors") if k in town})


class Diff(unittest.TestCase):
    def test_words(self):
        a = MB.load_data(); b = copy.deepcopy(a)
        m = next(x for x in b["modes"] if x["id"] == "gungame")
        m["rules"]["bw_xp_mult"] = "5"
        self.assertTrue(any("bw_xp_mult" in x and "-> 5" in x for x in MD.modes_lines(a, b)))
        self.assertEqual(MD.modes_lines(a, a), [])
        p, q = {"rulesets": [K.bullet_bank()]}, {"rulesets": [K.bullet_bank()]}
        q["rulesets"][0]["blocks"]["shop"]["items"][0]["price"] = 45
        self.assertEqual(len(MD.rulesets_lines(p, q)), 1)

    def test_a_folder_with_other_files_is_never_emptied(self):
        d = os.path.join(SB, "mine"); os.makedirs(d); Path(d, "photo.txt").write_text("keep")
        with self.assertRaises(SystemExit):
            MB.stage(MB.load_data(), d)
        self.assertTrue(os.path.isfile(os.path.join(d, "photo.txt")))


class Switch(unittest.TestCase):
    def setUp(self):
        self.k = os.path.join(SB, "kronos")
        self.f = os.path.join(self.k, "blackwing_modetest", "settings.json")
        self.old = (MB.KRONOS, SW.STORE, SW.STORE_DIR)
        MB.KRONOS, SW.STORE, SW.STORE_DIR = self.k, self.f, os.path.dirname(self.f)

    def tearDown(self):
        MB.KRONOS, SW.STORE, SW.STORE_DIR = self.old
        shutil.rmtree(os.path.dirname(self.f), ignore_errors=True)

    def on(self, text='{"values": {"mode": "hunt", "name": "Hunt", "n": "3"}}'):
        os.makedirs(os.path.dirname(self.f), exist_ok=True)
        Path(self.f).write_text(text)

    def test_off(self):
        self.assertEqual(MC.release_problems("release", self.k), [])
        self.assertEqual(SW.main(["release"]), 0)

    def test_missing_runtime_preserves_draft_and_existing_switch(self):
        self.on()
        old = Path(self.f).read_bytes()
        with tempfile.TemporaryDirectory(dir=SB) as root:
            hook = Path(root, "maker.gsc")
            hook.write_text("blackwing_modetest")
            script = Path(SW.extinction_script(root))
            script.parent.mkdir(parents=True)
            project = MB.load_data()
            with patch.object(MB, "KRONOS", root), patch.multiple(SW, KRONOS=root, GSC=str(hook), LAST=str(Path(root, "last"))):
                self.assertEqual(SW.turn_on("extinction"), 1)
                self.assertEqual(Path(self.f).read_bytes(), old)
                script.write_bytes(b"")
                menu = MB.menu_data(project)
                self.assertNotIn("bw_zm_category_extinction", MB.gen_block(menu))
                self.assertIn("bw_zm_category_hunt", MB.gen_block(menu))
                self.assertIn("bw_zm_category_extinction", MB.gen_block(project))
                lua = Path(root, "source.lua")
                lua.write_text(MB.gen_block(project))
                stage = Path(root, "stage")
                with patch.object(MB, "LUA_PATH", str(lua)):
                    MB.stage(menu, str(stage), project)
                self.assertNotIn("bw_zm_category_extinction", (stage / "lua" / MB.LUA_NAME).read_text())
                self.assertEqual(MB.load_data(stage / "data" / "modes.json")["modes"], project["modes"])
                script.write_bytes(b"presence fixture")
                self.assertIs(MB.menu_data(project), project)

    def test_on_blocks_a_release_but_not_your_own_game(self):
        for text in ('{"values": {"mode": "hunt", "name": "Hunt", "n": "3"}}', "broken"):
            self.on(text)
            self.assertEqual(MC.release_problems("release", self.k)[0][0], "ERROR")
            self.assertEqual(MC.release_problems("mod", self.k)[0][0], "WARN")
            self.assertEqual(SW.main(["release"]), 1)

    def test_bo3_export(self):
        import mode_bo3_export as B
        out = os.path.join(SB, "bo3")
        rp = os.path.join(SB, "rs.json")
        Path(rp).write_text(json.dumps({"rulesets": [K.bullet_bank(), K.template_ruleset("extinction", "extinction", "Extinction"), K.template_ruleset("purge", "purge", "Purge")]}))
        lines = []
        self.on()
        self.assertEqual(B.export(None, rp, out, compile_check=False, log=lines.append), 1)
        self.assertFalse(os.path.isdir(os.path.join(out, "scripts")), "nothing may be written while the switch is on")
        SW.main(["off"])
        rc = B.export(None, rp, out, compile_check=False, log=lines.append)
        self.assertEqual(rc, 0, "\n".join(map(str, lines[-25:])))
        self.assertTrue(any("LEFT OUT" in str(x) for x in lines))
        self.assertTrue(os.path.isfile(os.path.join(out, "scripts", "zm", "zm_bw_modes.gsc")))


if __name__ == "__main__":
    unittest.main()
