"""Character Maker tests: load/save round trip (no changes -> identical bytes), edits touch only their rows, new hero,
era picks, outside changes re-imported, restore. Works on COPIES of the real files in a temp folder.
Run:  py -3.12 -I "C:\\BO7 Kronos\\blackwing_bo7_prototype\\tools\\tests\\test_character_maker.py"
"""
import json, os, shutil, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import character_maker_core as C  # noqa: E402

REAL = C.Paths()
LUA_FILES = ["blackwing_heroes_data_post.lua", "blackwing_hero_extras_data_post.lua", "blackwing_hero_bodies_data_post.lua",
             "blackwing_hero_sections_data_post.lua", "blackwing_perks_data_post.lua", "blackwing_operators_post.lua",
             "blackwing_heroassault_post.lua"]
BO3_FILES = [r"sheets\player_characters.json", r"sheets\signature_perks.json", r"tools\hero_bone_totals.json",
             r"companion_mod\zm_outbreak_menu\ui\outbreak\frontend\outbreak_char_sections.lua"]


def strip_markers(text):
    return "".join(l for l in text.splitlines(True) if "-- CHARACTER MAKER " not in l)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="charmaker_test_")
        lua = os.path.join(self.tmp, "lua")
        bo3 = os.path.join(self.tmp, "bo3")
        os.makedirs(lua)
        for f in LUA_FILES:
            shutil.copy2(REAL.L(f), os.path.join(lua, f))
        for f in BO3_FILES:
            d = os.path.join(bo3, f)
            os.makedirs(os.path.dirname(d), exist_ok=True)
            shutil.copy2(os.path.join(REAL.bo3, f), d)
        os.makedirs(os.path.join(self.tmp, "images"))
        self.paths = C.Paths(lua=lua, bo3=bo3, images=os.path.join(self.tmp, "images"),
                             data_dir=os.path.join(self.tmp, "data"), backups=os.path.join(self.tmp, "backups"),
                             drive_zip=os.path.join(self.tmp, "no_zip.py"))
        self.orig = {p: C.read(p) for p in self.files()}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def files(self):
        p = self.paths
        return [p.heroes_lua, p.extras_lua, p.bodies_lua, p.sections_lua, p.bo3_sections, p.bo3_sig, p.heroassault_lua]

    def model(self):
        return C.Model(self.paths)

    def save(self, m):
        r = m.save(log=lambda s: None, run_zip=False)
        self.assertTrue(r["ok"], r.get("errors"))
        return r


class RoundTrip(Base):
    def test_rows_rebuild_exactly_from_the_current_files(self):
        m = self.model()
        self.assertEqual(len(m.heroes), len(C.block_lines(self.orig[self.paths.heroes_lua], "heroes")))
        for table, (attr, *_r) in C.BLOCKS.items():
            path = getattr(self.paths, attr)
            self.assertEqual(C.block_lines(C.read(path), table), m.render(table), table)

    def test_first_save_only_adds_marker_lines(self):
        m = self.model()
        self.save(m)
        for p in self.files():
            self.assertEqual(strip_markers(C.read(p)), strip_markers(self.orig[p]), p)
        # the BO3 files are not touched at all while there is nothing to write there
        self.assertEqual(C.read(self.paths.bo3_sections), self.orig[self.paths.bo3_sections])
        self.assertEqual(C.read(self.paths.bo3_sig), self.orig[self.paths.bo3_sig])

    def test_no_changes_identical_output(self):
        self.save(self.model())
        after = {p: C.read(p) for p in self.files() + [self.paths.json]}
        m2 = self.model()
        self.assertEqual([s for s in m2.messages if "outside" in s], [])
        self.assertEqual(m2.pending_changes(), [])
        for p, t in m2.outputs().items():
            self.assertEqual(t, after[p], p)
        r = m2.save(log=lambda s: None, run_zip=False)
        self.assertEqual(r["written"], [])
        for p, t in after.items():
            self.assertEqual(C.read(p), t, p)

    def test_json_is_stable(self):
        m = self.model()
        self.save(m)
        a = C.read(self.paths.json)
        self.assertEqual(self.model().json_text(), a)


class Edits(Base):
    def changed_lines(self, a, b):
        la, lb = a.splitlines(), b.splitlines()
        return [(x, y) for x, y in zip(la, lb) if x != y], len(la) - len(lb)

    def test_signature_perk_edit_touches_only_that_hero(self):
        m = self.model()
        self.save(m)
        before = {p: C.read(p) for p in self.files()}
        m = self.model()
        h = m.hero(5)
        m.set_sig(h, "light", "Test Perk", "dmg", 1.2)
        self.save(m)
        d, n = self.changed_lines(before[self.paths.heroes_lua], C.read(self.paths.heroes_lua))
        self.assertEqual(n, 0)
        self.assertEqual(len(d), 1)
        self.assertIn('idx=5,', d[0][1])
        self.assertIn('perk="Test Perk"', d[0][1])
        self.assertIn('desc="you hit 20 percent harder"', d[0][1])
        d, n = self.changed_lines(before[self.paths.extras_lua], C.read(self.paths.extras_lua))
        self.assertEqual((len(d), n), (1, 0))
        self.assertEqual(d[0][1], '    [5] = { "light", "Test Perk", "dmg", 1.2, "you hit 20 percent harder" },')
        sheet = json.load(open(self.paths.bo3_sig, encoding="utf-8"))
        old = json.loads(before[self.paths.bo3_sig])
        key = C.base_name(m.bo3_rows[h["bo3_id"]]["shown_name"])
        diff = [c for c in sheet["characters"] if c not in old["characters"]]
        self.assertEqual([c["name"] for c in diff], [key])
        self.assertEqual(diff[0]["perk"], "Test Perk")
        self.assertEqual(C.read(self.paths.bodies_lua), before[self.paths.bodies_lua])

    def test_new_character(self):
        m = self.model()
        n = len(m.heroes)
        h = m.new_hero("Test Trooper (2005)")
        self.assertEqual(h["idx"], n)
        self.assertEqual(m.era_of(h), 5)  # (2005) = REBELLION by the ported classifier
        self.assertEqual(h["row"]["name"], "TEST TROOPER (2005)")
        self.assertIn(h["sig"][2], C.SIG_KINDS)
        self.save(m)
        m2 = self.model()
        self.assertEqual(len(m2.heroes), n + 1)
        self.assertEqual(m2.hero(n)["row"]["name"], "TEST TROOPER (2005)")
        self.assertEqual([c for c in m2.lua_checks() if c[0] == "ERROR"], [])

    def test_era_pick_writes_both_games_and_goes_away_again(self):
        m = self.model()
        h = m.hero(1)  # LUKE SKYWALKER, auto THE NEW REPUBLIC
        self.assertEqual(m.auto_era("LUKE SKYWALKER"), 6)
        m.set_era(h, 2)
        self.save(m)
        self.assertIn('  HERO_TAB["LUKE SKYWALKER"] = S_OR', C.read(self.paths.sections_lua))
        self.assertIn('HERO_TAB["LUKE SKYWALKER"] = S_OR', C.read(self.paths.bo3_sections))
        m2 = self.model()
        self.assertEqual(m2.hero(1)["era_pick"], 2)
        S = m2._classifier(C.read(self.paths.sections_lua))
        self.assertEqual(int(S.of("LUKE SKYWALKER")), 2)
        m2.set_era(m2.hero(1), None)
        self.save(m2)
        self.assertEqual(strip_markers(C.read(self.paths.sections_lua)), strip_markers(self.orig[self.paths.sections_lua]))
        self.assertEqual(strip_markers(C.read(self.paths.bo3_sections)), strip_markers(self.orig[self.paths.bo3_sections]))

    def test_kit_pick(self):
        m = self.model()
        h = m.hero(9)
        h["row"]["kit"] = 1
        self.assertEqual(m.kit_of(h), 1)
        self.save(m)
        self.assertIn("kit=1 },", [l for l in C.read(self.paths.heroes_lua).splitlines() if "idx=9," in l][0])

    def test_outside_change_is_read_in(self):
        self.save(self.model())
        p = self.paths.bodies_lua
        t = C.read(p)
        t = t.replace('    [1] = "c_sat_zmb_hornet_zombie_male_robe_brown", -- LUKE SKYWALKER (86)',
                      '    [1] = "body_test_changed", -- LUKE SKYWALKER (50)')
        C.write(p, t)
        m = self.model()
        self.assertTrue(any("outside" in s for s in m.messages))
        self.assertEqual(m.hero(1)["body"], "body_test_changed")
        self.assertEqual(m.pending_changes(), [(self.paths.json, C.read(self.paths.json), m.json_text())])

    def test_restore_last_backup(self):
        self.save(self.model())
        before = {p: C.read(p) for p in self.files()}
        m = self.model()
        m.hero(3)["outfits"] = ["DEFAULT", "TEST OUTFIT"]
        r = self.save(m)
        self.assertNotEqual(C.read(self.paths.extras_lua), before[self.paths.extras_lua])
        self.assertEqual(m.last_backup(), r["backup"])
        m.restore(r["backup"], log=lambda s: None)
        self.assertEqual(C.read(self.paths.extras_lua), before[self.paths.extras_lua])

    def test_portrait(self):
        from PIL import Image
        src = os.path.join(self.tmp, "pic.png")
        Image.new("RGBA", (300, 200), (200, 10, 10, 255)).save(src)
        m = self.model()
        h = m.hero(737)
        self.assertEqual(h["row"]["img"], "")
        m.portrait_pending[737] = src
        self.save(m)
        img = m.hero(737)["row"]["img"]
        self.assertTrue(img.startswith("bw_face_"))
        out = Image.open(os.path.join(self.paths.images, img + ".png"))
        self.assertEqual(out.size, (256, 256))

    def test_portrait_already_in_game_is_reused(self):
        """11-29 baseline: a picture picked from the game's images folder is used by name, not copied again"""
        from PIL import Image
        have = os.path.join(self.paths.images, "bw_face_already_there.png")
        Image.new("RGB", (256, 256), (10, 200, 10)).save(have)
        m = self.model()
        self.assertEqual(m.hero(736)["row"]["img"], "")
        m.portrait_pending[736] = have
        self.save(m)
        self.assertEqual(m.hero(736)["row"]["img"], "bw_face_already_there")
        self.assertEqual(sorted(os.listdir(self.paths.images)), ["bw_face_already_there.png"])
        self.assertIn('img="bw_face_already_there"', C.read(self.paths.heroes_lua))

    def test_checks_run(self):
        res = self.model().check()
        self.assertEqual([c for c in res if c[0] == "ERROR"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
