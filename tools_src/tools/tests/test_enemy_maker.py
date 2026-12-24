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
        ok, said = B.restore_last()
        self.assertTrue(ok, said)
        self.assertIn("out again", said)
        self.assertFalse(os.path.isfile(B.MOD_GSC))
        self.assertFalse(B.restore_last()[0])                  # one write = one undo
        # the bundles cannot be packed: the old source comes back by itself, and there is nothing to undo
        B.build(os.path.join(SANDBOX, "stage"), apply=True)
        with open(B.MOD_GSC, encoding="utf-8") as fh:
            before = fh.read()
        d = B.load()
        d["settings"]["zombie_cap"] = 48
        real = B.NO_BUNDLE, B.BUNDLER
        B.NO_BUNDLE, B.BUNDLER = False, os.path.join(SANDBOX, "bad_bundler.py")
        with open(B.BUNDLER, "w", encoding="utf-8") as fh:
            fh.write("raise SystemExit(1)")
        try:
            self.assertFalse(B.build(os.path.join(SANDBOX, "stage"), apply=True, data=d)["ok"])
        finally:
            B.NO_BUNDLE, B.BUNDLER = real
        with open(B.MOD_GSC, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), before)
        self.assertTrue(B.restore_last()[0])
        self.assertFalse(os.path.isfile(B.MOD_GSC))
        # BO7 open: nothing is written and nothing is put back
        real, B.game_open = B.game_open, lambda: True
        try:
            self.assertFalse(B.build(os.path.join(SANDBOX, "stage"), apply=True)["ok"])
            self.assertFalse(os.path.isfile(B.MOD_GSC))
            self.assertIn("Close BO7", B.restore_last()[1])
        finally:
            B.game_open = real

    def test_6d_one_writer_at_a_time(self):
        """write and undo wait for the same lock as the Round Maker (bw_put_script.Turn)"""
        import threading
        import bw_put_script as P
        for work in (lambda: B._apply(__file__), B.restore_last):
            real, did = (B._apply_now, B._restore_now), []
            B._apply_now, B._restore_now = did.append, lambda: did.append(1)
            try:
                with P.Turn(B.BACKUP_ROOT, lambda s: None):
                    t = threading.Thread(target=work)
                    t.start()
                    t.join(1.5)
                    self.assertEqual(did, [] if os.name == "nt" else did)
                t.join(20)
                self.assertEqual(len(did), 1)
            finally:
                B._apply_now, B._restore_now = real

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
        a = g.index("bw_swz_dress_own()")      # detach( = BO7's own scripts use it, but only our characters are taken off with it
        self.assertEqual([i for i in range(len(g)) if g.startswith("self detach(", i) and i < a], [])
        bad = copy_sec = json.loads(json.dumps(B.load()))
        copy_sec["star_wars_zombies"]["bodies"].append({"class": "droid", "map": "zm_sat_ruby", "body": "c_sat_zmb_dlc2_zombie_hazmat_1",
                                                         "full_body": 0, "attach": ""})
        self.assertTrue(any("not loaded on zm_sat_ruby" in m for _l, _w, m in B.validate(bad)))
        self.assertFalse(B.sw_state()[0])
        B.sw_switch(True, 75)
        self.assertEqual(B.sw_state(), (True, "75"))
        B.sw_switch(False)
        self.assertFalse(B.sw_state()[0])
        # OFF keeps the choices, ON finds them again, "" takes the number away
        B.sw_switch(True, 40, False, "replace")
        B.sw_switch(False)
        B.sw_switch(True)
        v = B.sw_values()
        self.assertEqual((v["on"], v["pct"], v["own"], v["wear"]), ("1", "40", "0", "replace"))
        B.sw_switch(None, "")
        self.assertNotIn("pct", B.sw_values())
        self.assertTrue(B.sw_state()[0])
        # the command line: understood or refused, never half
        B.main(["swz", "off", "--own", "yes", "--wear", "OVER"])
        self.assertEqual((B.sw_values()["on"], B.sw_values()["own"], B.sw_values()["wear"]), ("0", "1", "over"))
        for bad_args in (["--own", "maybe"], ["--wear", "hat"], ["--pct", "150"], ["--pct"], ["--colour", "red"]):
            self.assertEqual(B.main(["swz", "on"] + bad_args), 2)
        self.assertEqual(B.main(["swz", "banana"]), 2)
        self.assertFalse(B.sw_state()[0])
        os.replace(B.SW_STORE, B.SW_STORE + ".used")

    def test_6c_my_characters(self):
        """12-22: the owner's own models on the zombies"""
        import sw_zombie_map as S
        k = B.KRONOS
        pack = os.path.join(k, "mods", "bw_test_chars")
        os.makedirs(pack, exist_ok=True)
        names = [r["body"] for r in S.own_rows()]
        self.assertEqual(len(names), len(set(names)))
        rows = [{"idx": i, "name": n, "model": n, "verts": 1000} for i, n in enumerate(names + ["bw_ch_din_djarin", "bw_ch_pilgrim_1621"])]
        with open(os.path.join(pack, "characters.json"), "w", encoding="utf-8") as fh:
            json.dump({"format": "blackwing_own_characters/1", "characters": rows}, fh)
        with open(os.path.join(pack, "mod.json"), "w", encoding="utf-8") as fh:
            json.dump({"name": "t", "requires": ["need_me"], "zone_maps": ["zm_sat_firefly"]}, fh)
        S._PACKS.clear()
        try:
            self.assertFalse(S.own_status()[0])
            self.assertIn("need_me", S.own_status()[1])
            os.makedirs(os.path.join(k, "mods", "need_me"), exist_ok=True)
            S._PACKS.clear()
            self.assertTrue(S.own_status()[0])
            self.assertIn("Ashes of the Damned", S.own_status()[1])
            # 13 packs, all off: one short line that names the right one
            en = {"bw_test_chars": False}
            for i in range(12):
                q = os.path.join(k, "mods", "bw_test_more_%02d" % i)
                os.makedirs(q)
                with open(os.path.join(q, "characters.json"), "w", encoding="utf-8") as fh:
                    json.dump({"format": "blackwing_own_characters/1", "characters": [{"model": "bw_ch_x%d" % i, "name": "x"}]}, fh)
                with open(os.path.join(q, "mod.json"), "w", encoding="utf-8") as fh:
                    json.dump({"name": "t", "zone_maps": ["zm_sat_firefly"]}, fh)
            mj = os.path.join(k, "mods.json")
            with open(mj, "w", encoding="utf-8") as fh:
                json.dump({"enabled": dict(en, **{"bw_test_more_%02d" % i: False for i in range(12)})}, fh)
            S._PACKS.clear()
            good, text = S.own_status()
            self.assertFalse(good)
            self.assertLess(len(text), 250)
            self.assertIn("bw_test_chars is switched OFF", text)
            # another pack is on, but none of the listed characters is in it: not good, and the check says so
            with open(mj, "w", encoding="utf-8") as fh:
                json.dump({"enabled": en}, fh)
            S._PACKS.clear()
            self.assertFalse(S.own_status()[0])
            self.assertTrue(any("switched OFF" in m for _l, _w, m in S.check_section(B.sw_section(B.load()))))
            os.replace(mj, mj + ".used")
            for i in range(12):
                shutil.rmtree(os.path.join(k, "mods", "bw_test_more_%02d" % i))
            S._PACKS.clear()
            self.assertIsNone(S.body_problem("bw_ch_din_djarin", "own"))
            self.assertIn("Thanksgiving", S.body_problem("bw_ch_pilgrim_1621", "own"))
            self.assertIn("no installed character pack", S.body_problem("bw_ch_nobody", "own"))
            self.assertIn("own characters", S.body_problem("bw_ch_din_djarin", "zm_sat_firefly"))
            self.assertIn("bw_ch_", S.body_problem("c_sat_zmb_zombie_frost", "own"))
            offered = [n for n, _l in S.candidates("own")]
            self.assertIn("bw_ch_din_djarin", offered)
            self.assertNotIn("bw_ch_pilgrim_1621", offered)
            # a PC with a smaller character pack: one warning, never a refused build
            with open(os.path.join(pack, "characters.json"), "w", encoding="utf-8") as fh:
                json.dump({"format": "blackwing_own_characters/1", "characters": rows[:5]}, fh)
            S._PACKS.clear()
            res = S.check_section(B.sw_section(B.load()))
            self.assertEqual([r for r in res if r[0] == "error"], [])
            self.assertEqual(len([r for r in res if "in no character pack" in r[2]]), 1)
        finally:
            shutil.rmtree(pack)
            for n in ["need_me"] + ["bw_test_more_%02d" % i for i in range(12)]:      # also when a check above failed
                shutil.rmtree(os.path.join(k, "mods", n), ignore_errors=True)
            if os.path.isfile(os.path.join(k, "mods.json")):
                os.replace(os.path.join(k, "mods.json"), os.path.join(k, "mods.json.used"))
            S._PACKS.clear()
        sec = B.sw_section(B.load())
        own = [b for b in sec["bodies"] if b["map"] == "own"]
        self.assertGreaterEqual(len(own), 60)
        self.assertEqual({b["class"] for b in own}, set(sec["classes"]))
        sec["bodies"] = [b for b in sec["bodies"] if b["body"] != "bw_ch_jawa_2005"]       # taken away by the owner: stays away
        self.assertFalse(any(b["body"] == "bw_ch_jawa_2005" for b in S.upgrade(sec)["bodies"]))
        # saved under a key of its own: an older Enemy Maker reads the file without one error, this one finds every row again
        d = B.load()
        d["star_wars_zombies"] = sec
        f = os.path.join(SANDBOX, "saved.json")
        B.save(d, f)
        with open(f, encoding="utf-8") as fh:
            raw = json.load(fh)["star_wars_zombies"]
        self.assertFalse(any(b["map"] == "own" for b in raw["bodies"]))
        self.assertGreaterEqual(len(raw["own_bodies"]), 59)
        key = lambda s: sorted((b["class"], b["map"], b["body"]) for b in s["bodies"])
        self.assertEqual(key(B.sw_section(B.load(f))), key(sec))
        self.assertTrue(any(b["map"] == "own" for b in d["star_wars_zombies"]["bodies"]))        # the open window keeps its rows
        g = B.gen_gsc(B.load())
        self.assertIn("trooper_white|own|bw_ch_stormtrooper_2017|1|-", g)
        a = g.index("bw_swz_dress_own()" + chr(10) + "{")
        body = g[a:g.index(chr(10) + "}" + chr(10), a)]
        a2 = g.index("bw_swz_pick_own()" + chr(10) + "{")
        self.assertIn("modelexists(", g[a2:g.index(chr(10) + "}" + chr(10), a2)])
        self.assertLess(body.index("bw_swz_pick_own()"), body.index("self attach("))
        self.assertLess(body.index("bw_swz_pick_own()"), body.index("detachall("))              # never undress a zombie for a model that is not there
        self.assertLess(body.index("bw_swz_hb = gettime()"), body.index("wait "))          # the main loop can see a broken thread
        self.assertLess(body.index("bw_swz_own = 1"), body.index("detachall("))
        self.assertIn("thread bw_swz_broken()", g)
        self.assertEqual(g.count("self.headmodel = undefined"), g.count("self.hatmodel = undefined"))
        self.assertIn("MOD_RIFLE_BULLET", g)
        B.sw_switch(True, 100, True, "over")
        B.sw_switch(True)                                                                  # keeps what was chosen
        v = B.sw_values()
        self.assertEqual((v["pct"], v["own"], v["wear"]), ("100", "1", "over"))
        B.sw_switch(False)
        os.replace(B.SW_STORE, B.SW_STORE + ".used2")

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
        self.assertEqual(app.lk_map.get(), "own")
        self.assertTrue(app.lk_bt.get_children())            # my characters are the first list the window shows
        self.assertEqual(app.own_choice(), ("", True, "auto"))
        # a choice made while the switch is off is kept, also for the next window
        app.own_pct.set("40 %")
        app.own_on.set(0)
        app.own_changed()
        self.assertEqual((B.sw_state(), B.sw_values()["own"]), ((False, "40"), "0"))
        app.do_swz(True) if os.path.isfile(B.MOD_GSC) else B.sw_switch(True, *app.own_choice())
        app.do_swz(False)
        self.assertEqual(M.App(tk.Toplevel(root)).own_choice(), (40, False, "auto"))
        app.own_pct.set("")
        app.own_changed()
        self.assertNotIn("pct", B.sw_values())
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
        # at its own size every button, the REFUSED line and the error list can be seen, also with a look picked
        root.geometry("1360x880+-3000+-3000")
        root.deiconify()
        for tab in app.nb.tabs():
            if app.nb.tab(tab, "text") == "ZOMBIE LOOKS":
                app.nb.select(tab)
        app.sec["bodies"].append({"class": "droid", "map": "own", "body": "bw_ch_BAD", "full_body": 1, "attach": ""})
        app.look_problems()
        for text in ("short", "a long line " * 25):
            app.own_lbl.configure(text=text)
            root.update()
            self.assertGreaterEqual(app.log.winfo_height(), 80)
            self.assertIn("REFUSED", app.lk_prob.cget("text"))
            for w in (app.lk_prob, app.lk_add, app.lk_total):
                self.assertTrue(w.winfo_viewable())
                self.assertGreaterEqual(w.winfo_height(), w.winfo_reqheight())
            self.assertGreaterEqual(app.lk_bt.winfo_height(), 60)
        app.logline("LAST LINE")
        self.assertTrue(app.log.get("1.0", "end").rstrip(chr(10)).endswith("LAST LINE"))
        self.assertTrue(app.log.bbox("end-2c"))                # the newest line is on the screen
        app.sec["bodies"].pop()
        app.look_new()
        self.assertIn("look_1", app.sec["classes"])
        app.dirty = False
        root.destroy()


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(SANDBOX, ignore_errors=True)
