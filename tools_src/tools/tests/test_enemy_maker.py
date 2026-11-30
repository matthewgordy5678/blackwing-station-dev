"""Enemy Maker tests (main pc helper ENEMY MAKER, 11-29). Run: py -3 tools\\tests\\test_enemy_maker.py
Uses a sandbox copy of the data + a sandbox Kronos folder: the real mod / switch files are never touched.
The compile check uses the real acts.exe when it is there."""
import json
import os
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_DATA = os.path.join(os.path.dirname(TOOLS), "data", "enemies", "enemies.json")
SANDBOX = tempfile.mkdtemp(prefix="bw_enemymaker_test_")
os.makedirs(os.path.join(SANDBOX, "wb", "data", "enemies"))
os.makedirs(os.path.join(SANDBOX, "wb", "tools"))
shutil.copy2(REAL_DATA, os.path.join(SANDBOX, "wb", "data", "enemies", "enemies.json"))
REAL_KRONOS = r"C:\BO7 Kronos\cod25\kronos"
os.makedirs(os.path.join(SANDBOX, "kronos", "mods", "blackwing_menu", "scripts"))
# builtin audit + Forge AI lists read the real (read-only) mods through symlink-free copies of the folders it needs
for d in ("forge_tool", "phantom_menu", "custom_perks"):
    src = os.path.join(REAL_KRONOS, "mods", d)
    if os.path.isdir(src):
        shutil.copytree(src, os.path.join(SANDBOX, "kronos", "mods", d), ignore=shutil.ignore_patterns("compiled", "images"))
_SRC = "gsc_src" if os.path.isdir(os.path.join(REAL_KRONOS, "mods", "blackwing_menu", "gsc_src")) else "scripts"  # GSC 64 LIMIT
os.makedirs(os.path.join(SANDBOX, "kronos", "mods", "blackwing_menu", _SRC), exist_ok=True)
for p in os.listdir(os.path.join(REAL_KRONOS, "mods", "blackwing_menu", _SRC)):
    if p.endswith(".gsc") and p != "zm_blackwing_enemies.gsc":
        shutil.copy2(os.path.join(REAL_KRONOS, "mods", "blackwing_menu", _SRC, p),
                     os.path.join(SANDBOX, "kronos", "mods", "blackwing_menu", _SRC, p))
os.environ["BW_ENEMYMAKER_WORKBENCH"] = os.path.join(SANDBOX, "wb")
os.environ["BW_ENEMYMAKER_KRONOS"] = os.path.join(SANDBOX, "kronos")
os.environ["BW_ENEMYMAKER_BACKUP"] = os.path.join(SANDBOX, "backups")
os.environ["BW_ENEMYMAKER_NO_BUNDLE"] = "1"   # the sandbox never runs gsc_bundle.py install on the real mod
sys.path.insert(0, TOOLS)
import enemy_build as B  # noqa: E402

# acts.exe: the real one (bw_paths.acts()); it only reads the staged GSC and writes into the sandbox


class T(unittest.TestCase):
    def test_1_seed_data_valid(self):
        d = B.load()
        errs = [p for p in B.validate(d) if p[0] == "error"]
        self.assertEqual(errs, [])
        ids = {e["id"] for e in d["enemies"]}
        for need in ("lava_fiend", "b1_droid", "droideka", "tactical_droid"):
            self.assertIn(need, ids)
        self.assertEqual(d["settings"]["zombie_cap"], 56)

    def test_2_round_plan(self):
        d = B.load()
        t = {rn: (srn, [r[0] for r in rows], boss) for rn, srn, rows, _sp, boss in B.round_table(d, 30)}
        self.assertEqual(t[10][0], "PURGE PROTOCOL")
        self.assertEqual(t[10][2], "tactical_droid")
        self.assertIn("b1_droid", t[10][1])
        self.assertNotIn("lava_fiend", t[4][1])
        self.assertIn("lava_fiend", t[5][1])
        # Harvest: no Star Wars round or enemy
        h = {rn: (srn, [r[0] for r in rows]) for rn, srn, rows, _sp, _b in B.round_table(d, 30, harvest=True)}
        self.assertNotEqual(h[10][0], "PURGE PROTOCOL")
        self.assertNotIn("lava_fiend", h[6][1])
        self.assertIn("scarecrow", h[6][1])

    def test_3_formulas(self):
        e = B.new_enemy("x")
        e["health"].update({"mode": "bo3", "pct": 100})
        self.assertEqual(B.health_at(e, 1), 150)
        self.assertEqual(B.health_at(e, 9), 950)
        self.assertEqual(B.health_at(e, 10), 1045)
        e["health"].update({"mode": "linear", "base": 3000, "per_round": 250, "per_player_pct": 35, "max": 60000})
        self.assertEqual(B.health_at(e, 11), 5500)
        self.assertEqual(B.health_at(e, 11, 3), 9350)
        self.assertIn("walk", B.speed_at(e, 1))

    def test_4_bad_data_caught(self):
        d = B.load()
        d["enemies"][0]["fallback"] = "nobody"
        d["enemies"][1]["ability"] = "shoot"
        d["enemies"][1]["ability_args"] = [1]
        d["special_rounds"][0]["boss"] = "ghost"
        msgs = " | ".join(m for lv, w, m in B.validate(d) if lv == "error")
        self.assertIn("fallback nobody", msgs)
        self.assertIn("needs 4 numbers", msgs)
        self.assertIn("boss ghost", msgs)

    def test_5_gsc_generated_no_literal_zero(self):
        g = B.gen_gsc(B.load())
        self.assertNotIn("@DATA@", g)
        self.assertIn('level.bw_en_cap = 56;', g)
        self.assertIn('level.bw_en_allow_body = int("0");', g)
        self.assertIn("lava_fiend|Lava Fiend|variant|zombie_base", g)
        self.assertIn("purge|PURGE PROTOCOL|5|10|", g)

    def test_6_build_apply_and_switch(self):
        r = B.build(os.path.join(SANDBOX, "stage"), apply=True)
        self.assertTrue(r["ok"], json.dumps(r["steps"], indent=1))
        self.assertTrue(os.path.isfile(B.MOD_GSC))
        if os.path.isfile(B.ACTS or ""):
            self.assertEqual(r.get("getzero"), 0)
        # second build: identical, no new copy
        r2 = B.build(os.path.join(SANDBOX, "stage"), apply=True)
        self.assertTrue(r2["ok"])
        self.assertEqual(r2["changed"], [])
        self.assertFalse(B.switch_state())
        B.switch(True)
        self.assertTrue(B.switch_state())
        with open(B.STORE, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["values"]["on"], "1")
        B.switch(False)
        self.assertFalse(B.switch_state())
        self.assertIn("removed", B.restore_last())
        self.assertFalse(os.path.isfile(B.MOD_GSC))

    def test_6b_star_wars_zombies(self):
        import sw_zombie_map as S
        sec = B.sw_section(B.load())
        self.assertGreaterEqual(len([t for t in sec["bo3_types"] if t["source"].startswith("Battlefront")]), 37)
        cls = {t["bo3"]: t["class"] for t in sec["bo3_types"]}
        self.assertEqual(cls["zm_outbreak_imp_stormtrooper"], "trooper_white")
        self.assertEqual(cls["zm_outbreak_cis_b1"], "droid")
        self.assertEqual(cls["zm_outbreak_tusken"], "robed")
        self.assertEqual(cls["zm_outbreak_reb_wookiee"], "creature")
        self.assertEqual([e for e in S.check_bodies() if e[0] == "error"], [])
        # every class has a body on every stock Zombies map (its own or the every-map list)
        for c in sec["classes"]:
            for m in S.MAPS:
                self.assertTrue(any(b["class"] == c and b["map"] in (m, "any") for b in sec["bodies"]), (c, m))
        g = B.gen_gsc(B.load())
        self.assertNotIn("@SWDATA@", g)
        self.assertIn("trooper_white|zm_sat_firefly|c_sat_zmb_farm_zombie_overalls_male_heavy_white|0|c_sat_zmb_zombie_armored_light_armor_helmet", g)
        self.assertIn('bw_harvest_feast_play', g)
        self.assertNotIn("detach(", g)   # only detachall (proven in Kronos)
        bad = copy_sec = json.loads(json.dumps(B.load()))
        copy_sec["star_wars_zombies"]["bodies"].append({"class": "droid", "map": "zm_sat_ruby", "body": "c_sat_zmb_dlc2_zombie_hazmat_1",
                                                         "full_body": 0, "attach": ""})
        self.assertTrue(any("not loaded on zm_sat_ruby" in m for _l, _w, m in B.validate(bad)))
        self.assertFalse(B.sw_state()[0])
        B.sw_switch(True, 75)
        self.assertEqual(B.sw_state(), (True, "75"))
        B.sw_switch(False)
        self.assertFalse(B.sw_state()[0])

    def test_7_assets(self):
        ai = B.search_assets("ai", "mangler")
        self.assertTrue(any(n == "sat_spawner_zombie_mangler_zm" for n, _l, _p in ai))
        self.assertIn("zombie_disciple", B.subclasses())
        fx = B.search_assets("fx", "napalm")
        self.assertTrue(fx)

    def test_8_window_smoke(self):
        import tkinter as tk
        import importlib.util
        spec = importlib.util.spec_from_file_location("enemy_maker", os.path.join(TOOLS, "enemy_maker.pyw"))
        M = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(M)
        root = tk.Tk()
        root.withdraw()
        app = M.App(root)
        app.tree.selection_set("3")
        app.on_select()
        self.assertEqual(app.cur["id"], "lava_fiend")
        app.v["weight"].set("40")
        self.assertEqual(app.cur["weight"], 40)
        app.v["ability"].set("shield")
        self.assertEqual(len(app.cur["ability_args"]), 3)
        self.assertTrue(app.dirty)
        self.assertIn("Lava Fiend", app.pv_t.get("1.0", "end"))
        app.new_enemy()
        self.assertEqual(app.data["enemies"][-1]["id"], "new_enemy_1")
        self.assertTrue(app.check())
        M.AssetPicker(app, "ai", "t", lambda n: None, "mangler").destroy()
        # ZOMBIE LOOKS tab: pick a look, change its %, add a body the map loads, refuse what it does not
        import sw_zombie_map as S
        app.lk_tv.selection_set("trooper_white")
        app.on_look()
        app.lk_v["pct"].set("12")
        self.assertEqual(app.sec["classes"]["trooper_white"]["pct"], 12)
        app.lk_v["first_round"].set("4")
        self.assertEqual(app.sec["classes"]["trooper_white"]["first_round"], 4)
        app.lk_map.set("zm_sat_hornet")
        offered = app.lk_pk.get_children()
        self.assertTrue(offered)
        self.assertFalse(any("shirtless" in n or "mangler" in n for n in offered))
        self.assertTrue(all(S.loaded_on(n, "zm_sat_hornet") for n in offered))
        self.assertNotIn("c_sat_zmb_farm_zombie_overalls_male_heavy_white", offered)   # Firefly / Ztron only
        n0 = len(app.sec["bodies"])
        app.lk_pk.selection_set(offered[0])
        app.look_body_add()
        self.assertEqual(len(app.sec["bodies"]), n0 + 1)
        self.assertEqual(app.sec["bodies"][-1]["map"], "zm_sat_hornet")
        self.assertIn("not loaded on zm_sat_hornet", S.body_problem("c_sat_zmb_farm_zombie_overalls_male_heavy_white", "zm_sat_hornet"))
        self.assertIn("shirtless", S.body_problem("c_sat_zmb_farm_zombie_shirtless_male", "zm_sat_firefly"))
        self.assertIn("boss", S.body_problem("c_t10_zmb_amalgam", "zm_sat_firefly"))
        self.assertTrue(app.check())
        app.look_new()
        self.assertIn("look_1", app.sec["classes"])
        app.dirty = False
        root.destroy()


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(SANDBOX, ignore_errors=True)
