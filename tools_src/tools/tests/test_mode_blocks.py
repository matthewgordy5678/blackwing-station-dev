"""Mode Maker BUILDING BLOCKS tests (12-01). Offline: never touches the game or the live mod.

    py -3.12 -I tools\\tests\\test_mode_blocks.py [-v]

Covers tools\\mode_blocks.py: block checks (the GUI's validation), price curves (Python = Lua, the GSC uses the same
integer math), the round-by-round preview, merging a rule set's Select Match card into the modes, the generated GSC
runtime (no literal 0, rows never have an empty field, acts compile + 0 GetZero when acts.exe is there), the generated
F7 MODE SHOP Lua (lupa: syntax, no new globals, every row's val / act), and mode_build's Write to mod path in a
sandbox: no rule set shipped = the old output, a shipped one adds the card, the runtime and the shop Lua.
"""
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import mode_blocks as MBK  # noqa: E402
import mode_build as MB  # noqa: E402

ZERO_RE = re.compile(r"(?<![\w.\"])0(?![\w.\"])")


def gsc_code_only(t):
    return re.sub(r'"[^"]*"', '""', "\n".join(ln for ln in t.splitlines() if not ln.strip().startswith("//")))


def errors(rs, enemies=None):
    return [p for p in MBK.validate_ruleset(rs, MBK.load_enemies() if enemies is None else enemies)
            if p[0] == "ERROR"]


class Blocks(unittest.TestCase):
    def setUp(self):
        self.bb = MBK.bullet_bank()
        self.en = MBK.load_enemies()

    def test_bullet_bank_is_valid(self):
        self.assertEqual(errors(self.bb, self.en), [])
        for b in MBK.BLOCKS:
            self.assertTrue(MBK.block(self.bb, b)["on"], b)

    def test_ammo_economy_needs_a_weapon(self):
        self.bb["blocks"]["economy"]["weapon"] = ""
        self.assertTrue(any("starting weapon" in p[2] for p in errors(self.bb)))
        self.bb["blocks"]["economy"]["weapon"] = "iw9_pi_golf17"
        self.assertFalse(any("starting weapon" in p[2] for p in errors(self.bb)))

    def test_boss_waves_need_a_known_boss(self):
        self.bb["blocks"]["waves"]["bosses"] = []
        self.assertTrue(any("need a boss" in p[2] for p in errors(self.bb)))
        if self.en:
            self.bb["blocks"]["waves"]["bosses"] = ["no_such_boss"]
            self.assertTrue(any("not in the Enemy Maker" in p[2] for p in errors(self.bb, self.en)))

    def test_pick3_needs_three(self):
        self.bb["blocks"]["pick3"]["pool"] = self.bb["blocks"]["pick3"]["pool"][:2]
        self.assertTrue(any("at least 3" in p[2] for p in errors(self.bb)))

    def test_meta_needs_a_way_to_earn(self):
        m = self.bb["blocks"]["meta"]
        m.update(per_boss=0, per_wave=0, per_rounds=0)
        self.assertTrue(any("no way to earn" in p[2] for p in errors(self.bb)))

    def test_points_currency_keeps_stock_payout(self):
        self.bb["blocks"]["economy"].update(currency="points", stock_points="off")
        self.assertTrue(any("needs the stock points payout kept" in p[2] for p in errors(self.bb)))

    def test_field_ranges_and_bad_text(self):
        self.bb["blocks"]["shop"]["items"][0]["max"] = 999
        self.bb["blocks"]["waves"]["text"] = 'bad "quote"'
        e = errors(self.bb)
        self.assertTrue(any("Max level" in p[2] for p in e))
        self.assertTrue(any("Wave start message" in p[2] for p in e))

    def test_unsupported_stat_is_a_warning_and_left_out_of_the_gsc(self):
        self.bb["blocks"]["shop"]["items"].append({"id": "rof", "name": "Rapid Fire", "stat": "fire_rate", "step": 10,
                                                   "max": 3, "price": 50, "curve": "linear", "grow": 10})
        probs = MBK.validate_ruleset(self.bb, self.en)
        self.assertTrue(any(p[0] == "WARN" and "GSC CAN'T DO IT YET" in p[2] for p in probs))
        self.assertEqual(errors(self.bb, self.en), [])
        self.assertNotIn("fire_rate", MBK.gsc_data_fn([self.bb], self.en))

    def test_duplicate_ids(self):
        d = {"rulesets": [self.bb, copy.deepcopy(self.bb)]}
        self.assertTrue(any("used by another rule set" in p[2] for p in MBK.validate_all(d, self.en)))

    def test_new_ruleset_defaults(self):
        rs = MBK.new_ruleset("my_mode", "My Mode")
        self.assertEqual(errors(rs, self.en), [])
        self.assertTrue(any("changes nothing" in p[2] for p in MBK.validate_ruleset(rs, self.en)))


class Prices(unittest.TestCase):
    def test_python_curves(self):
        self.assertEqual([MBK.price(30, "linear", 20, lv) for lv in range(4)], [30, 50, 70, 90])
        self.assertEqual([MBK.price(40, "exp", 25, lv) for lv in range(4)], [40, 50, 62, 77])

    def test_lua_matches_python(self):
        try:
            L = MB.lua_runtime()
        except ImportError:
            self.skipTest("lupa missing")
        src = MBK.LUA_TEMPLATE
        body = src[src.index("  local function price("):src.index("  local function send(")]
        f = L.execute("return function(base, curve, grow, lv)\n" + body + "\n return price(base, curve, grow, lv) end")
        for base, curve, grow in ((40, "exp", 25), (50, "exp", 40), (30, "linear", 20), (80, "linear", 0)):
            for lv in range(10):
                self.assertEqual(f(base, curve, grow, lv), MBK.price(base, curve, grow, lv), (base, curve, grow, lv))


class Preview(unittest.TestCase):
    def test_rows_and_waves(self):
        rows = MBK.preview(MBK.bullet_bank(), 20)
        self.assertEqual(len(rows), 20)
        self.assertEqual([r["round"] for r in rows if r["wave"]], [5, 10, 15, 20])
        self.assertTrue(all(r["balance"] >= 0 for r in rows))
        self.assertTrue(any(r["bought"] for r in rows))
        self.assertGreater(rows[-1]["tokens"], 0)
        txt = MBK.preview_text(rows)
        self.assertIn("BOSS WAVE 1", txt)

    def test_points_ruleset_preview(self):
        rs = MBK.new_ruleset("pts", "Points Test")
        rs["blocks"]["economy"].update(on=True, currency="points", per_kill=10)
        self.assertEqual(len(MBK.preview(rs, 5)), 5)


class Generate(unittest.TestCase):
    def setUp(self):
        self.bb = MBK.bullet_bank()
        self.data = MB.load_data()

    def test_card_merge(self):
        merged, used = MBK.merged_modes(self.data, {"rulesets": [self.bb]})
        m = merged["modes"][-1]
        self.assertEqual(len(merged["modes"]), len(self.data["modes"]) + 1)
        self.assertEqual(m["rules"][MBK.MODE_DVAR], "bullet_bank")
        self.assertEqual([p for p in MB.validate(merged) if p[0] == "ERROR"], [])
        self.assertNotIn(MBK.MODE_DVAR, [p[2] for p in MB.validate(merged) if "GSC CAN'T" in p[2]])
        merged2, used2 = MBK.merged_modes(self.data, {"rulesets": [self.bb]}, ship_only=True)
        self.assertEqual((len(merged2["modes"]), used2), (len(self.data["modes"]), []))
        self.assertEqual(len(MB.modes_only(merged)["modes"]), len(self.data["modes"]))

    def test_gsc_runtime_rules(self):
        merged, used = MBK.merged_modes(self.data, {"rulesets": [self.bb]})
        g = MBK.gen_gsc(merged, used)
        self.assertEqual(ZERO_RE.findall(gsc_code_only(g)), [])
        self.assertEqual(g.count("{"), g.count("}"))
        self.assertEqual(g.count("autoexec "), 2)  # bw_mm_init + bw_rs_init: one script, two entry points
        rows = re.findall(r'level\.bw_rs_(?:it|pl|mt|bs)\[level\.bw_rs_\w+\.size\] = "([^"]*)";', g)
        self.assertEqual(len(rows), 7 + 6 + 4 + 2)
        for r in rows:
            self.assertNotIn("||", r)
            self.assertFalse(r.startswith("|") or r.endswith("|"), r)
        for u in MBK.GSC_USINGS:
            self.assertIn("#using %s;" % u, g)
        self.assertEqual(MBK.gen_gsc(self.data, []), MB.gen_gsc(self.data))
        # every level / self field written in the runtime avoids the names other scripts use
        others = set()
        for fn in os.listdir(MB.SCRIPTS):
            if fn.endswith(".gsc") and fn != MB.GSC_NAME:
                others |= set(re.findall(r"\b(?:level|self)\.(bw_rs_\w+)", MB.read_text(os.path.join(MB.SCRIPTS, fn))))
        mine = set(re.findall(r"\b(?:level|self)\.(bw_rs_\w+)", MBK.GSC_RUNTIME))
        self.assertEqual(mine & others, set())

    def test_gsc_compiles_without_getzero(self):
        if not MB.ACTS or not os.path.isfile(MB.ACTS):
            self.skipTest("acts.exe missing")
        merged, used = MBK.merged_modes(self.data, {"rulesets": [self.bb]})
        tmp = tempfile.mkdtemp(prefix="bw_modeblocks_")
        try:
            os.makedirs(os.path.join(tmp, "scripts"))
            MB.write_text(os.path.join(tmp, "scripts", MB.GSC_NAME), MBK.gen_gsc(merged, used))
            saved = copy.deepcopy(MB.RESULT)
            MB.RESULT.update({"steps": [], "errors": [], "warnings": []})
            MB.check_gsc(merged, tmp)
            steps, errs = list(MB.RESULT["steps"]), list(MB.RESULT["errors"])
            MB.RESULT.clear()
            MB.RESULT.update(saved)
            self.assertEqual(errs, [], steps)
            self.assertTrue(any("GetZero = 0" in s["detail"] for s in steps), steps)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_shop_lua(self):
        try:
            MB.lua_runtime()
        except ImportError:
            self.skipTest("lupa missing")
        other = MBK.new_ruleset("counter_mode", "Counter Mode")
        other["blocks"]["economy"].update(on=True, currency="counter", label="scrap", start=10, per_kill=1)
        other["blocks"]["shop"].update(on=True, items=[{"id": "d", "name": "Dmg", "stat": "damage_pct", "step": 5,
                                                        "max": 3, "price": 5, "curve": "linear", "grow": 5}])
        src = MBK.gen_shop_lua([self.bb, other])
        res = MBK.check_shop_lua(src, [self.bb, other])
        bad = [r for r in res if not r[0]]
        self.assertEqual(bad, [], res)


class WriteToModSandbox(unittest.TestCase):
    """mode_build build (no --apply) in a sandbox copy: what Write to mod would write"""

    def run_build(self, ship):
        sb = tempfile.mkdtemp(prefix="bw_modeblocks_sb_")
        try:
            wb = os.path.join(sb, "wb")
            kr = os.path.join(sb, "kronos")
            mod = os.path.join(kr, "mods", "blackwing_menu")
            os.makedirs(os.path.join(wb, "data", "modes"))
            os.makedirs(os.path.join(mod, "lua"))
            os.makedirs(os.path.join(mod, "images"))
            shutil.copy2(MB.DATA_JSON, os.path.join(wb, "data", "modes", "modes.json"))
            shutil.copy2(MB.LUA_PATH, os.path.join(mod, "lua"))
            shutil.copytree(MB.SCRIPTS, os.path.join(mod, "gsc_src"))
            bb = MBK.bullet_bank()
            bb["ship"] = ship
            with open(os.path.join(wb, "data", "modes", "rulesets.json"), "w", encoding="utf-8") as fh:
                # the Extinction card in modes.json needs its rule set beside it
                json.dump({"version": 1, "rulesets": [bb] + [r for r in MBK.load_rulesets()["rulesets"] if r["id"] == "extinction"]}, fh)
            env = dict(os.environ, BW_MODEMAKER_WORKBENCH=wb, BW_MODEMAKER_KRONOS=kr,
                       BW_MODEMAKER_BACKUP=os.path.join(sb, "backups"), BW_MODEMAKER_NO_ZIP="1",
                       BW_MODEBLOCKS_ENEMIES=MBK.ENEMIES_JSON)
            env.pop("BW_MODEBLOCKS_RULESETS", None)
            st = os.path.join(sb, "stage")
            r = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "mode_build.py"), "build", "--stage", st],
                               capture_output=True, text=True, env=env, errors="replace", timeout=900)
            res = {}
            for ln in r.stdout.splitlines():
                if ln.startswith("RESULT "):
                    res = json.loads(ln[7:])
            files = {os.path.relpath(os.path.join(dp, f), st) for dp, _d, fs in os.walk(st) for f in fs}
            gsc = MB.read_text(os.path.join(st, "scripts", MB.GSC_NAME))
            lua = MB.read_text(os.path.join(st, "lua", MB.LUA_NAME))
            with open(os.path.join(st, "data", "modes.json"), encoding="utf-8") as fh:
                data = json.load(fh)
            return res, files, gsc, lua, data, r.stdout
        finally:
            shutil.rmtree(sb, ignore_errors=True)

    def test_not_shipped_is_the_old_output(self):
        res, files, gsc, lua, data, out = self.run_build(False)
        self.assertTrue(res.get("ok"), out[-1500:])
        self.assertNotIn(os.path.join("lua", MBK.SHOP_LUA), files)
        self.assertNotIn("bw_rs_main", gsc)
        self.assertNotIn("bullet_bank", lua)

    def test_shipped_adds_card_runtime_and_shop(self):
        res, files, gsc, lua, data, out = self.run_build(True)
        self.assertTrue(res.get("ok"), out[-1500:])
        self.assertIn(os.path.join("lua", MBK.SHOP_LUA), files)
        self.assertIn("bw_rs_main", gsc)
        self.assertIn('"bw_rs_mode", "bullet_bank"', lua)
        self.assertFalse(any(m.get("made_by") == "ruleset" for m in data["modes"]))
        self.assertTrue(any("blackwing_modeshop_post.lua" in c for c in res.get("would_change") or []))


if __name__ == "__main__":
    unittest.main()
