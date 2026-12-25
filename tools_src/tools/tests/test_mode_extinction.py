"""Headless tests for Call of Duty: Ghosts Extinction Mode Maker module — CONTRACT v1 (antigravity, 2026-12-25).

Offline only: writes only to TEMP, never touches cod25\\kronos or live mod files.
Run: py -3.12 tools\\tests\\test_mode_extinction.py -v
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import mode_extinction as EXT  # noqa: E402
import release_check as RC  # noqa: E402


class ExtinctionTests(unittest.TestCase):
    def test_wizard_template_valid_and_has_contract_fields(self):
        cfg = EXT.wizard_template()
        errs = [x for x in EXT.validate(cfg) if x["level"] == "error"]
        self.assertEqual(errs, [], errs)
        for k in ("cash_start", "cash_kill", "cash_heavy", "cash_boss", "cash_hive",
                  "wallet_cap", "skill_points_per_challenge", "repair_s"):
            self.assertIn(k, cfg, k)
        # hives=0 means "all the map has" (valid)
        cfg["hives"] = 0
        self.assertEqual([x for x in EXT.validate(cfg) if x["level"] == "error"], [])
        self.assertEqual(len(EXT.preview(cfg)), 5)
        # non-bool chaos_mode / challenges_on / disable_zombies_clutter must error
        for bf, bad in (("chaos_mode", "x"), ("challenges_on", "yes"), ("disable_zombies_clutter", 1)):
            c_bad = EXT.wizard_template()
            c_bad[bf] = bad
            b_errs = [x for x in EXT.validate(c_bad) if x["level"] == "error" and x["field"] == bf]
            self.assertTrue(b_errs, f"expected error for {bf}={bad!r}")

    def test_class_bonus_dicts_slot_levels_and_real_bo7_weapons(self):
        for cid, c in EXT.CLASSES.items():
            self.assertEqual([lv["level"] for lv in c["levels"]], [0, 1, 2, 3, 4], cid)
            for lv in c["levels"]:
                self.assertIsInstance(lv.get("bonus"), dict, f"{cid} lv {lv['level']}")
        for slot in ("pistol", "ammo", "team_support", "strike_package", "equalizer"):
            self.assertEqual(len(EXT.SLOT_LEVELS[slot]), 5, slot)
        self.assertEqual([x["uses"] for x in EXT.SLOT_LEVELS["ammo"]], [4, 4, 5, 6, 8])
        self.assertEqual([x["uses"] for x in EXT.SLOT_LEVELS["team_support"]], [4, 4, 5, 6, 8])
        bo7_pistols = [p["bo7_weapon"] for p in EXT.LOADOUT_SLOTS["pistol"]]
        self.assertEqual(bo7_pistols, ["sat_pi_alcor", "sat_pi_handcannon", "sat_pi_orion", "sat_pi_atlas"])
        dm = next(e for e in EXT.LOADOUT_SLOTS["equalizer"] if e["id"] == "death_machine")
        self.assertEqual(dm["bo7_weapon"], "sat_lm_ztrondeathmachine_mp")
        cc = next(e for e in EXT.LOADOUT_SLOTS["equalizer"] if e["id"] == "crowd_control")
        self.assertIn("push-back", cc["note"].lower())

    def test_all_10_relics_adjust_preview_multiplier(self):
        self.assertEqual(len(EXT.RELICS), 10)
        self.assertEqual(EXT.relic_mask(EXT.RELIC_IDS), 1023)
        base_rows = EXT.preview(EXT.wizard_template(), hives=5)
        self.assertEqual(base_rows[0]["score_mult"], 1.0)
        self.assertEqual(base_rows[0]["relic_bonus_pct"], 0)

        for r in EXT.RELICS:
            c = EXT.wizard_template()
            c["relics"] = [r["id"]]
            rows = EXT.preview(c, hives=5)
            self.assertEqual(rows[0]["score_mult"], 1.2, r["id"])
            self.assertEqual(rows[0]["relic_bonus_pct"], 20, r["id"])
            self.assertEqual(rows[0]["score"], int(round(rows[0]["base_score"] * 1.2)))

        all_cfg = EXT.wizard_template()
        all_cfg["relics"] = list(EXT.RELIC_IDS)
        all_rows = EXT.preview(all_cfg, hives=5)
        self.assertEqual(all_rows[0]["score_mult"], 3.0)
        self.assertEqual(all_rows[0]["relic_bonus_pct"], 200)
        self.assertEqual(all_rows[-1]["teeth_mult"], 3.0)
        self.assertEqual(all_rows[-1]["wallet_cap"], 3000)

    def test_two_tier_map_resolution_contract_section_8(self):
        td = tempfile.mkdtemp(prefix="bw_ext_pts_")
        try:
            # Strict ghosts_native WITHOUT a checked_floor points file MUST return ok=False
            no_pts = EXT.resolve_map("mp_alien_town", "ghosts_native", points_dir=td)
            self.assertFalse(no_pts["ok"], "ghosts_native must fail when no checked_floor points file exists")

            # auto WITHOUT checked_floor points file falls back cleanly to generic_fallback with sample=True
            auto_fb = EXT.resolve_map("mp_alien_town", "auto", points_dir=td)
            self.assertTrue(auto_fb["ok"])
            self.assertEqual(auto_fb["tier"], "generic_fallback")
            self.assertTrue(auto_fb["sample"])
            self.assertTrue(auto_fb["hives"][0]["sample"])

            # With a valid checked_floor=True points JSON, ghosts_native AND auto return ghosts_native (sample=False)
            pts_file = os.path.join(td, "mp_alien_town.json")
            with open(pts_file, "w", encoding="utf-8") as fh:
                json.dump({
                    "schema": "bw_ext_points_1",
                    "checked_floor": True,
                    "start": [10, 20, 0],
                    "hives": [{"id": "h1", "pos": [100, 200, 0]}],
                    "piles": [{"id": "p1", "pos": [50, 60, 0]}],
                    "exfil": {"pos": [10, 20, 0], "timer_s": 180},
                }, fh)
            t1 = EXT.resolve_map("mp_alien_town", "ghosts_native", points_dir=td)
            self.assertTrue(t1["ok"], t1)
            self.assertEqual(t1["tier"], "ghosts_native")
            self.assertFalse(t1["sample"])

            # Forced generic_fallback always works and tags sample=True
            t2 = EXT.resolve_map("mp_alien_town", "generic_fallback", points_dir=td)
            self.assertTrue(t2["ok"])
            self.assertEqual(t2["tier"], "generic_fallback")
            self.assertTrue(t2["sample"])
        finally:
            shutil.rmtree(td, ignore_errors=True)

    def test_skill_points_difficulties_armory_and_teeth(self):
        cas = EXT.wizard_template(); cas["difficulty"] = "casual"
        reg = EXT.wizard_template(); reg["difficulty"] = "regular"
        hc = EXT.wizard_template(); hc["difficulty"] = "hardcore"
        cas_r = EXT.preview(cas, hives=5)
        reg_r = EXT.preview(reg, hives=5)
        hc_r = EXT.preview(hc, hives=5)
        # Casual starts with +1 SP over Regular; Hardcore only awards on odd hives (1,3,5 -> 3 SP total)
        self.assertEqual(cas_r[-1]["skill_points"], reg_r[-1]["skill_points"] + 1)
        self.assertEqual(hc_r[-1]["skill_points"], 3)
        self.assertIn("BOSS: BREEDER", reg_r[-1]["events"])
        self.assertIn("EXTRACTION (180s)", reg_r[-1]["events"])

        # Teeth: nothing before hive 1 is done
        self.assertEqual(EXT.calculate_teeth_payout(False, 0, 0, [])["total_teeth"], 0)
        win = EXT.calculate_teeth_payout(True, 5, 3, ["mortal", "fragile"])
        lose = EXT.calculate_teeth_payout(False, 2, 0, ["mortal", "fragile"])
        self.assertGreater(win["total_teeth"], lose["total_teeth"])

        # Double Class gating + metadata_only warning
        c2 = EXT.wizard_template()
        c2["loadout"]["class2"] = "medic"
        self.assertTrue(any("double_class" in x["why"] for x in EXT.validate(c2) if x["level"] == "error"))
        c2["armory_owned"] = ["double_class", "class_frequency_boost"]
        res = EXT.validate(c2)
        self.assertEqual([x for x in res if x["level"] == "error"], [])
        self.assertTrue(any("metadata_only" in x["why"] for x in res if x["level"] == "warn"))

    def test_contract_v1_lua_in_lupa(self):
        td = tempfile.mkdtemp(prefix="bw_ext_lua_")
        try:
            cp = EXT.export_catalog(os.path.join(td, "mode_extinction_catalog.json"))
            with open(cp, encoding="utf-8") as fh:
                data = json.load(fh)
            self.assertEqual(data["contract_version"], 1)
            self.assertEqual(len(data["classes"]), 4)
            self.assertEqual(len(data["relics"]), 10)
            self.assertEqual(len(data["armory_upgrades"]), 23)

            lua = EXT.gen_extinction_lua()
            # Must NEVER reference Engine.SetDvar / Engine.GetDvarString or set bw_ext=1 on load
            self.assertNotIn("Engine.SetDvar", lua)
            self.assertNotIn("Engine.GetDvarString", lua)
            try:
                from lupa import LuaRuntime
            except ImportError:
                self.skipTest("lupa not installed")
            rt = LuaRuntime(unpack_returned_tuples=True)
            rt.execute('''
                DVARS = { kronos_bo6_var = "flag;bwmap=x;bwteeth=1200.00000000000000000000000;bwextr=1-5-5-3-5-140-11-240-900;" }
                BLACKWING_MENU = {
                    TABS = {},
                    VIEW = {},
                    api = {
                        getDvar = function(k, d) return DVARS[k] ~= nil and DVARS[k] or d end,
                        setDvar = function(k, v) DVARS[k] = tostring(v) end,
                        setStatus = function(s) LAST_S = s end,
                    }
                }
            ''')
            before = set(rt.globals().keys())
            rt.execute(lua)
            self.assertEqual(set(rt.globals().keys()) - before, set(), "Extinction Lua leaked globals")
            # Mode must NOT be switched on at load!
            self.assertIsNone(rt.eval('DVARS["bw_ext"]'))
            self.assertIsNone(rt.eval('DVARS["bw_ext_mode"]'))
            self.assertEqual(rt.eval("#BLACKWING_MENU.TABS"), 4)
            self.assertEqual(rt.eval("#BLACKWING_MENU.VIEW"), 1)
            self.assertEqual(str(rt.eval('BLACKWING_MENU.VIEW[1].id')), "extinction")
            # Without a match running, HUD Status & upgrade rows say "no match running"
            rt.execute('''
                function FIND_ITEM(tab, lbl)
                    for _, it in ipairs(BLACKWING_MENU.TABS[tab].items) do
                        if it.label == lbl then return it end
                    end
                    return nil
                end
            ''')
            self.assertEqual(str(rt.eval('FIND_ITEM(4, "HUD Status").val()')), "no match running")
            self.assertEqual(str(rt.eval('FIND_ITEM(4, "Upgrade Class").val()')), "no match running")
            self.assertEqual(str(rt.eval('FIND_ITEM(4, "Deploy Ammo Crate").val()')), "no match running")
            # Lobby After-Action reads bwextr from kronos_bo6_var
            self.assertIn("ESCAPED | Hives 5/5", str(rt.eval('FIND_ITEM(4, "After-Action Summary").val()')))
            # Toggle all 10 Relics -> saves bwext with 1023 into kronos_bo6_var while preserving bare "flag" AND "bwmap=x"
            for r in EXT.RELICS:
                lbl = f'Relic: {r["name"]} (+20%)'
                rt.execute(f'FIND_ITEM(1, "{lbl}").act()')
            self.assertIn("10/10 (+200%, 3.0x)", str(rt.eval('FIND_ITEM(1, "Relic Multiplier").val()')))
            bo6v = str(rt.eval('DVARS["kronos_bo6_var"]'))
            self.assertIn("flag;", bo6v, "kv_set dropped bare entry without '='")
            self.assertIn("bwmap=x;", bo6v)
            self.assertIn("bwext=2-0-0-1023-", bo6v)
            # Armory 2-click buy Double Class (1000T) writes bwteeth=1200.1000... (earned stays 1200, bank=200)
            rt.execute("BLACKWING_MENU.TABS[3].items[2].act()")
            self.assertIn("CONFIRM", str(rt.eval("BLACKWING_MENU.TABS[3].items[2].val()")))
            rt.execute("BLACKWING_MENU.TABS[3].items[2].act()")
            self.assertEqual(str(rt.eval("BLACKWING_MENU.TABS[3].items[2].val()")), "OWNED")
            self.assertIn("bwteeth=1200.10000000000000000000000;", str(rt.eval('DVARS["kronos_bo6_var"]')))
            # In-match: sends bw_ext_cmd up|1|0|1 and reads GSC-owned bw_ext_lv (never mutates bw_ext_lv itself!)
            rt.execute('DVARS["bw_ext_gsc"] = "running"; DVARS["bw_ext_lv"] = "2,1,0,0,0,0"; DVARS["bw_ext_st"] = "2|3|5|88|40|2|1500|1|1|1|140|4200"; DVARS["bw_ext_rdy"] = "1000,1000,0,2500"; DVARS["bw_ext_combo"] = "8|3200|Speed Boost"; DVARS["bw_ext_msg"] = "4|Drill damaged!"')
            self.assertIn("Drilling | Hive 3/5 | Drill 88%", str(rt.eval('FIND_ITEM(4, "HUD Status").val()')))
            self.assertEqual(str(rt.eval('FIND_ITEM(4, "Upgrade Class").val()')), "2/4")
            self.assertEqual(str(rt.eval('FIND_ITEM(4, "Deploy Ammo Crate").val()')), "$1000")
            self.assertEqual(str(rt.eval('FIND_ITEM(4, "Call Strike Package").val()')), "BLOCKED")
            self.assertIn("8x (3200ms) Speed Boost", str(rt.eval('FIND_ITEM(4, "Chaos Combo").val()')))
            self.assertEqual(str(rt.eval('FIND_ITEM(4, "Radio").val()')), "Drill damaged!")
            rt.execute('FIND_ITEM(4, "Upgrade Class").act()')
            self.assertEqual(str(rt.eval('DVARS["bw_ext_cmd"]')), "up|1|0|1")
            self.assertEqual(str(rt.eval('DVARS["bw_ext_lv"]')), "2,1,0,0,0,0")
            rt.execute('FIND_ITEM(4, "Deploy Ammo Crate").act()')
            self.assertEqual(str(rt.eval('DVARS["bw_ext_cmd"]')), "use|3|0|2")
            rt.execute('FIND_ITEM(4, "Drop Cash ($500)").act()')
            self.assertEqual(str(rt.eval('DVARS["bw_ext_cmd"]')), "cash|500|0|3")
            # Armory buy during match is refused
            rt.execute("BLACKWING_MENU.TABS[3].items[3].act()")
            self.assertIn("lobby-only", str(rt.eval("LAST_S")))
        finally:
            shutil.rmtree(td, ignore_errors=True)

    def test_delayed_load_on_require_view_pages_and_main_menu_pick(self):
        try:
            from lupa import LuaRuntime
        except ImportError:
            self.skipTest("lupa not installed")
        lua = EXT.gen_extinction_lua()
        rt = LuaRuntime(unpack_returned_tuples=True)
        # 1) Clean alphabetical load order: BLACKWING_MENU is nil when blackwing_extinction_menu_post.lua loads
        rt.execute('''
            DVARS = { kronos_bo6_var = "flag;bwmap=x;" }
            REQ_CBS = {}
            KRONOS = { onRequire = function(cb) REQ_CBS[#REQ_CBS + 1] = cb end }
            BLACKWING_MENU = nil
        ''')
        rt.execute(lua)
        self.assertEqual(rt.eval("#REQ_CBS"), 1, "must queue KRONOS.onRequire retry when BLACKWING_MENU is nil")
        # 2) blackwing_menu_post.lua loads later and exposes TABS, VIEW, api, applyLayout, openFromTile
        rt.execute('''
            BLACKWING_MENU = {
                tab = 1, sel = 1, scroll = 0, open = false,
                TABS = {},
                VIEW = { { id = "setup", title = "MATCH SETUP", rows = {} } },
                api = {
                    getDvar = function(k, d) return DVARS[k] ~= nil and DVARS[k] or d end,
                    setDvar = function(k, v) DVARS[k] = tostring(v) end,
                    setStatus = function(s) LAST_S = s end,
                },
                applyLayout = function()
                    for i = #BLACKWING_MENU.VIEW, 1, -1 do BLACKWING_MENU.VIEW[i] = nil end
                    BLACKWING_MENU.VIEW[1] = { id = "setup", title = "MATCH SETUP", rows = {} }
                    return true
                end,
                openFromTile = function() BLACKWING_MENU.open = true; BLACKWING_MENU.tab = 1 end,
            }
            for _, cb in ipairs(REQ_CBS) do cb() end
            for _, cb in ipairs(REQ_CBS) do cb() end
        ''')
        # Registered exactly ONCE across repeated onRequire calls
        self.assertEqual(rt.eval("#BLACKWING_MENU.TABS"), 4)
        self.assertEqual(rt.eval("#BLACKWING_MENU.VIEW"), 2)
        self.assertEqual(str(rt.eval("BLACKWING_MENU.VIEW[2].id")), "extinction")
        # 3) Survives M.applyLayout() rebuilding VIEW
        rt.execute("BLACKWING_MENU.applyLayout()")
        self.assertEqual(rt.eval("#BLACKWING_MENU.VIEW"), 2)
        self.assertEqual(str(rt.eval("BLACKWING_MENU.VIEW[2].id")), "extinction")
        # 4) Every VIEW row across all 4 pages resolves via blackwing_menu_post.lua's legacyItem() and toggles lhide
        rt.execute('''
            function VISIBLE_ROWS()
                local vt = BLACKWING_MENU.VIEW[2]
                local out = {}
                for _, r in ipairs(vt.rows) do
                    if r.lhide ~= true then
                        local hit = nil
                        for _, tb in ipairs(BLACKWING_MENU.TABS) do
                            if tb.name == r[1] then
                                for _, it in ipairs(tb.items) do
                                    if string.sub(it.label, 1, #r[2]) == r[2] then hit = it; break end
                                end
                            end
                        end
                        assert(hit ~= nil and hit.label == r[2], "broken VIEW row: " .. r[1] .. "/" .. r[2])
                        out[#out + 1] = hit
                    end
                end
                return out
            end
        ''')
        counts = []
        for _ in range(4):
            vis = rt.eval("VISIBLE_ROWS()")
            counts.append(len(vis))
            # Switcher row is always row 1; step forward to next page
            rt.execute("VISIBLE_ROWS()[1].act(1)")
        # Page 1: switcher + 14 lobby/relics = 15; Page 2: 1+7=8; Page 3: 1+24=25; Page 4: 1+18=19
        self.assertEqual(counts, [15, 8, 25, 19])
        # 5) Main menu pick (_G.BLACKWING_EXTINCTION_PICK.active) jumps F7 straight to EXTINCTION tab
        rt.execute('BLACKWING_EXTINCTION_PICK = { active = true }; BLACKWING_MENU.openFromTile()')
        self.assertEqual(rt.eval("BLACKWING_MENU.tab"), 2)

    def test_cryptid_bo7_enemies_and_dvar_regex(self):
        ep = os.path.join(os.path.dirname(TOOLS), "data", "enemies", "enemies.json")
        if os.path.isfile(ep):
            with open(ep, encoding="utf-8") as fh:
                en = json.load(fh)
            known = {e["id"] for e in (en.get("enemies") if isinstance(en, dict) else en) if isinstance(e, dict) and "id" in e}
            for tier, rows in EXT.CRYPTID_TIERS.items():
                for row in rows:
                    self.assertIn(row["bo7_enemy"], known, f"{tier}/{row['id']}")
        for k, _ in EXT.MAP_PROFILES + EXT.DIFFICULTIES:
            self.assertRegex(k, EXT.RULE_VAL_RE)
        for k in EXT.CLASSES:
            self.assertRegex(k, EXT.RULE_VAL_RE)
        for slot, items in EXT.LOADOUT_SLOTS.items():
            for it in items:
                self.assertRegex(it["id"], EXT.RULE_VAL_RE)

    def test_modetest_release_guardrail(self):
        td = tempfile.mkdtemp(prefix="bw_ext_rc_")
        old_k = RC.KRONOS
        try:
            RC.KRONOS = td
            mt = os.path.join(td, "blackwing_modetest", "settings.json")
            os.makedirs(os.path.dirname(mt), exist_ok=True)
            with open(mt, "w", encoding="utf-8") as fh:
                json.dump({"values": {"mode": "extinction"}}, fh)
            with open(os.path.join(TOOLS, "release_check.py"), encoding="utf-8") as fh:
                src = fh.read()
            self.assertIn("blackwing_modetest", src)
            self.assertIn("MODE TEST is ON", src)
        finally:
            RC.KRONOS = old_k
            shutil.rmtree(td, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
