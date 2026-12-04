"""ZOMBIE DIFFICULTY tests (claude-zm-difficulty, 12-01). Run: py -3.12 tools\\tests\\test_zm_difficulty.py

One place for the presets (rounds.json "presets") -> Round Maker window, BO7 GSC data (difficulty profiles + names),
the F7 row (blackwing_menu_post.lua M.DIFF_NAMES), the Menu Maker row and the BO3 export. Sandbox like
test_round_maker.py: the real data, the real mod and D:\\zm_bo7_staging are only READ (the staged / installed menu Lua);
nothing outside the temp folder is written. The compile test uses the real acts.exe when it is there."""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WB_REAL = os.path.dirname(TOOLS)
SANDBOX = tempfile.mkdtemp(prefix="bw_zmdiff_test_")
WB = os.path.join(SANDBOX, "wb")
for rel in (("data", "enemies", "enemies.json"), ("data", "map_zombie_settings.json"), ("data", "rounds", "rounds.json")):
    src = os.path.join(WB_REAL, *rel)
    if os.path.isfile(src):
        os.makedirs(os.path.dirname(os.path.join(WB, *rel)), exist_ok=True)
        shutil.copy2(src, os.path.join(WB, *rel))
os.environ["BW_ROUNDS_WORKBENCH"] = WB
os.environ["BW_ROUNDS_STAGE"] = os.path.join(SANDBOX, "stage")
os.environ["BW_BO3_EXPORT_OUT"] = os.path.join(SANDBOX, "bo3")
sys.path.insert(0, TOOLS)
import round_build as R  # noqa: E402

MENU_LUA_CANDIDATES = (
    r"C:\BO7 Kronos\cod25\kronos\mods\blackwing_menu\lua\blackwing_menu_post.lua",
    r"D:\zm_bo7_staging\zm_difficulty\lua\blackwing_menu_post.lua",
)
TEMPLATE = os.path.join(TOOLS, "enemy_gsc_template.gsc")


def menu_lua():
    """the menu Lua that has the row: installed first, else the staged copy (None = neither)"""
    for p in MENU_LUA_CANDIDATES:
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as fh:
                t = fh.read()
            if "12-01 ZOMBIE DIFFICULTY" in t:
                return p, t
    return None, None


def real_data():
    with open(os.path.join(WB_REAL, "data", "rounds", "rounds.json"), encoding="utf-8") as fh:
        return json.load(fh)


class T(unittest.TestCase):
    def setUp(self):
        shutil.copy2(os.path.join(WB_REAL, "data", "rounds", "rounds.json"), R.DATA_JSON)
        R.refresh_presets()

    # ---------------------------------------------------------------- one place
    def test_01_presets_live_in_rounds_json(self):
        d = real_data()
        self.assertIsInstance(d.get("presets"), list, "rounds.json has no \"presets\" list")
        self.assertEqual([p["key"] for p in d["presets"]], list(R.BUILTIN_PRESET_ORDER))
        for p in d["presets"]:
            for f in ("label", "count", "health", "speed", "max_alive", "spawn_delay_pct", "special_every_pct"):
                self.assertIn(f, p, "preset %s lacks %s" % (p["key"], f))
        self.assertEqual(R.difficulty_names(d), ["Off", "Easy", "BO3 Classic", "Hard", "Insane", "Custom"])
        self.assertEqual(R.difficulty_values(d), ["0", "1", "2", "3", "4", "5"])

    def test_02_window_presets_follow_the_data(self):
        d = R.load()
        d["presets"][2]["label"] = "Tough"
        d["presets"][2]["max_alive"] = 40
        R.save(d)
        R.load()
        self.assertEqual(R.PRESETS["hard"]["label"], "Tough")
        self.assertEqual(R.PRESETS["hard"]["max_alive"], 40)
        self.assertEqual(R.apply_preset(R.default_settings(), "hard")["max_alive"], 40)
        self.assertEqual(R.difficulty_names()[3], "Tough")
        self.assertIn('"Tough"', R.gsc_block(R.load()))

    def test_03_missing_or_bad_presets_fall_back(self):
        d = R.load()
        d["presets"] = [{"key": "Bad Key!"}, "x"]
        self.assertEqual(R.presets_from(d)[0], R.BUILTIN_PRESET_ORDER)
        del d["presets"]
        self.assertEqual(R.presets_from(d)[0], R.BUILTIN_PRESET_ORDER)
        self.assertIn("presets", R.seed_data())
        d = R.load()
        d["presets"] = d["presets"][:3]
        self.assertTrue(any(w == "presets" for _l, w, _t in R.validate(d)))

    # ---------------------------------------------------------------- BO7 data
    def test_04_gsc_block_difficulty_profiles(self):
        d = R.load()
        blk = R.gsc_block(d)
        names = re.findall(r'level\.bw_rm_dn\[level\.bw_rm_dn\.size\] = "([^"]*)";', blk)
        self.assertEqual(names, R.difficulty_names(d))
        pf = re.findall(r'level\.bw_rm_diff\[level\.bw_rm_diff\.size\] = (int\("0"\)|-?\d+);', blk)
        pf = [0 if v == 'int("0")' else int(v) for v in pf]
        self.assertEqual(len(pf), len(names))
        self.assertEqual(pf[0], -1)
        self.assertEqual(pf[-1], -1)
        prof = dict((0 if a == 'int("0")' else int(a), b) for a, b in
                    re.findall(r'level\.bw_rm_prof\[(int\("0"\)|\d+)\] = "([^"]*)";', blk))
        for i, key in enumerate(R.PRESET_ORDER, 1):
            f = prof[pf[i]].split("|")
            self.assertEqual(len(f), 13)
            self.assertEqual(f[11], key, "difficulty %d -> profile %d is not preset %s" % (i, pf[i], key))
            p = R.PRESETS[key]
            self.assertEqual(int(f[1]), p["max_alive"])
            self.assertEqual(int(f[2]), p["spawn_delay_pct"])
            self.assertEqual(int(f[12]), p["special_every_pct"])
        # the map rows never name a difficulty profile, and map profiles keep their numbers (All maps = 0)
        maps = re.findall(r'level\.bw_rm_maps\[level\.bw_rm_maps\.size\] = "([^"]*)";', blk)
        self.assertFalse([m for m in maps if m.startswith("@")])
        self.assertIn("*|0", maps)
        # difficulty presets are in the data even with the Round Maker switched off
        self.assertFalse(d.get("enabled"))
        self.assertIn('level.bw_rm_on = int("0");', blk)

    def test_05_health_count_differ_by_difficulty(self):
        d = R.load()
        easy, hard, insane = (R.difficulty_settings(d, k) for k in ("easy", "hard", "insane"))
        self.assertLess(R.count_at(easy, 10), R.count_at(hard, 10))
        self.assertLess(R.health_at(hard, 15), R.health_at(insane, 15))
        self.assertGreater(R.speed_mix(insane, 5)[2] + R.speed_mix(insane, 5)[3], R.speed_mix(easy, 5)[2])

    def test_06_special_round_frequency(self):
        s = R.difficulty_settings(R.load(), "insane")
        s["special_rounds"] = [{"id": "dogs", "name": "DOGS", "every": 6, "first": 5, "mix": {"x": 100}}]
        s["replace_enemy_rounds"] = True
        hits = [rn for rn in range(1, 20) if R.special_round_at(s, rn, {"special_rounds": []})]
        self.assertEqual(hits, [5, 8, 11, 14, 17])       # every 6 x 50 % = every 3
        s["special_every_pct"] = 100
        hits = [rn for rn in range(1, 20) if R.special_round_at(s, rn, {"special_rounds": []})]
        self.assertEqual(hits, [5, 11, 17])

    def test_07_template_difficulty_code(self):
        with open(TEMPLATE, encoding="utf-8") as fh:
            t = fh.read()
        for need in ('getdvar("bw_zm_diff")', 'setdvar("bw_zm_diff", "")', "bw_rm_choose()", "bw_rm_unload()",
                     '"bwdiff="', 'getdvar("kronos_bo6_var")', "iprintlnbold(level.bw_rm_btx)", "level.bw_rm_dn = [];",
                     "level.bw_rm_diff = [];", "!isdefined(level.bw_rm_dhook)", "level.bw_en_evn"):
            self.assertIn(need, t)
        # Kronos rule: no literal 0 in the new functions (int("0") / level.bw_rm_z instead)
        for fn in ("bw_rm_diff_now", "bw_rm_choose", "bw_rm_unload", "bw_rm_banner"):
            body = t[t.index("\n" + fn + "()") if ("\n" + fn + "()") in t else t.index("\n" + fn + "("):]
            body = body[:body.index("\n}\n")]
            code = re.sub(r'"[^"]*"', '""', re.sub(r"//[^\n]*", "", body))
            self.assertIsNone(re.search(r"(?<![\w.])0(?![\w.])", code), fn + " has a literal 0")

    def test_08_compiles_with_difficulty(self):
        text = R.gen_enemies_gsc()
        self.assertIn("bw_rm_choose", text)
        self.assertIn('level.bw_rm_dn[level.bw_rm_dn.size] = "Insane";', text)
        acts = R._acts()
        if not acts or not os.path.isfile(acts):
            self.skipTest("acts.exe not on this PC")
        p = os.path.join(SANDBOX, "zm_blackwing_enemies.gsc")
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        ok, det = R.compile_one(p, os.path.join(SANDBOX, "work"))
        self.assertTrue(ok, det)
        self.assertIn("GetZero 0", det)

    # ---------------------------------------------------------------- menu
    def test_09_menu_row(self):
        row = R.difficulty_menu_row(R.load())
        self.assertEqual(row["key"], "PLAY/Zombie Difficulty")
        self.assertEqual(row["export"]["dvar"], "bw_zm_diff")
        self.assertEqual(len(row["export"]["values"]), len(row["export"]["labels"]))
        self.assertFalse(row["custom"])

    def test_10_menu_lua_names_match(self):
        p, t = menu_lua()
        if not t:
            self.skipTest("no menu Lua with the Zombie Difficulty row (staged or installed)")
        m = re.search(r"M\.DIFF_NAMES = \{([^}]*)\}", t)
        self.assertTrue(m, p)
        self.assertEqual(re.findall(r'"([^"]*)"', m.group(1)), R.difficulty_names(real_data()),
                         "F7 row names differ from rounds.json presets: change M.DIFF_NAMES in " + p)
        self.assertIn('{ "PLAY", "Zombie Difficulty", "Zombie Difficulty",', t)
        self.assertIn('setDvar("bw_zm_diff", want)', t)
        self.assertIn('handoffWrite("bwdiff"', t)
        import menu_maker_core as mm
        res = mm.lua_check(t, "menu")
        self.assertIsNone(res["error"])
        self.assertEqual(res["globals"], [])
        self.assertLess(res["max_constants"], mm.MAX_CONSTANTS)

    def test_11_menu_lua_act_behaviour(self):
        """runs the row's own act / val in lupa with stand-ins: cycles 0..5 both ways, saves bwdiff, green / red bar"""
        p, t = menu_lua()
        if not t:
            self.skipTest("no menu Lua with the Zombie Difficulty row")
        try:
            from lupa import lua51
        except ImportError:
            self.skipTest("lupa missing")
        i = t.index('{ label = "Zombie Difficulty"')
        item = t[i:t.index("end },", t.index("act = function(d)", i)) + len("end }")]
        bad = re.search(r"local BAD_WORDS = (\{.*?\})\n", t, re.S).group(1)
        names = re.search(r"(M\.DIFF_NAMES = \{[^}]*\})", t).group(1)
        L = lua51.LuaRuntime(unpack_returned_tuples=True)
        make = L.eval("""function(saveOk, matchOn)
          local M = { }
          local log = { dvars = {}, status = {}, saved = {} }
          local BAD_WORDS = %s
          local function setStatus(msg)
            local low, tone = string.lower(msg), "ok"
            for _, w in ipairs(BAD_WORDS) do if string.find(low, w, 1, true) then tone = "bad" end end
            log.status[#log.status + 1] = tone .. ":" .. msg
          end
          local function setDvar(k, v) log.dvars[#log.dvars + 1] = k .. "=" .. v end
          local function inMatch() return matchOn end
          %s
          M.diffSave = function() log.saved[#log.saved + 1] = M.zmDiff; return saveOk end
          local item = %s
          return M, item, log
        end""" % (bad, names, item))
        M, item, log = make(True, True)
        seen = []
        for _ in range(6):
            item.act(1)
            seen.append(M.zmDiff)
        self.assertEqual(list(seen), [1, 2, 3, 4, 5, 0])
        item.act(-1)
        self.assertEqual(M.zmDiff, 5)
        self.assertEqual(item.val(), "CUSTOM")
        M.zmDiff = 0
        self.assertEqual(item.val(), "OFF")
        st = list(log.status.values())
        self.assertTrue(all(s.startswith("ok:") for s in st), st)
        self.assertIn("ok:Zombie Difficulty: Easy - from the next round", st)
        self.assertIn("bw_zm_diff=1", list(log.dvars.values()))
        M, item, log = make(False, False)
        item.act(1)
        st = list(log.status.values())
        self.assertTrue(st[0].startswith("bad:"), st)
        self.assertEqual(len(log.dvars), 0)

    # ---------------------------------------------------------------- BO3
    def test_12_bo3_export_has_difficulty(self):
        out = R.bo3_export(R.load(), log=lambda m: None)
        with open(os.path.join(out, "scripts", "zm", "zm_bw_rounds.gsc"), encoding="utf-8") as fh:
            g = fh.read()
        for need in ('GetDvarInt("bw_zm_diff")', "function diff_check()", "diff_check();", "function choose_profile(d)",
                     'return array("Off", "Easy", "BO3 Classic", "Hard", "Insane", "Custom");', "IPrintLnBold",
                     "function stock_max(max_num, n_round)", "level.max_zombie_func = &max_zombies"):
            self.assertIn(need, g)
        self.assertEqual(g.count("{"), g.count("}"))
        self.assertNotIn('keys["@', g)
        with open(os.path.join(out, "menu_row.json"), encoding="utf-8") as fh:
            row = json.load(fh)
        self.assertEqual(row["export"]["dvar"], "bw_zm_diff")
        with open(os.path.join(out, "README.md"), encoding="utf-8") as fh:
            self.assertIn("Zombie Difficulty", fh.read())


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(SANDBOX, ignore_errors=True)
