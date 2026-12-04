"""Tests for Blackwing Perk Machine Maker (tools\\perk_machine_core.py, perk_machine_maker.pyw) and the random-perk /
hint / sound rows it added to tools\\map_import.py machine_rows + the loader template.

    py -3.12 tools\\tests\\test_perk_machine_maker.py          all (the BO3 compile needs acts.exe; ~30 s)

Everything is written into a sandbox in %TEMP% (design dir, map projects copies, BO3 output): data\\maps, the BO3
project and kronos\\mods are only read.
"""
import copy
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
SANDBOX = tempfile.mkdtemp(prefix="bw_pmm_test_")
os.environ["BW_PERK_MACHINES_DIR"] = os.path.join(SANDBOX, "designs")
os.environ["BW_PERK_MACHINES_BO3_OUT"] = os.path.join(SANDBOX, "bo3")
os.environ["BW_PERK_MACHINES_STAGING"] = os.path.join(SANDBOX, "staging")
import perk_machine_core as C  # noqa: E402
import map_import as MI  # noqa: E402

KEYS = [k for k in ("imp_mustafar_m_lf", "imp_giant_fb_lf", "imp_harvest_lf") if os.path.isfile(C.project_path(k))]


def rd(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def sandbox_maps(key):
    """copy the project (+ its start-room truth file) into a sandbox maps dir -> dir"""
    md = os.path.join(SANDBOX, "maps_" + key)
    os.makedirs(md, exist_ok=True)
    shutil.copy2(C.project_path(key), os.path.join(md, key + ".json"))
    sr = C.startroom_maps().get(key)
    if sr and sr[1] and os.path.isfile(os.path.join(C.MAPS_DIR, sr[1])):
        shutil.copy2(os.path.join(C.MAPS_DIR, sr[1]), os.path.join(md, sr[1]))
    return md


class Core(unittest.TestCase):
    def test_perks_and_defaults(self):
        self.assertGreaterEqual(len(C.perks()), 215)
        d = {"project": "x", "machines": []}
        m = C.new_machine(d, "perk", "arc_discharge", pos=[0, 0, 0])
        self.assertEqual(m["bo7_model"], "t10_zm_machine_elemental_pop_on")
        self.assertIn(m["glow"], C.OUTLINE_RGB)
        self.assertIn(m["bo7_model"], C.BO7_MODEL_NAMES)
        r = C.new_machine(d, "random", pos=[0, 0, 0])
        self.assertEqual(r["bo7_model"], C.RANDOM_BO7_MODEL)
        self.assertEqual(r["price"], 1500)
        s = C.new_machine(d, "stock", stock="Juggernog", pos=[0, 0, 0])
        self.assertEqual(C.machine_perk_id(s), "midi_chlorian_tonic")
        self.assertEqual(s["bo3"]["prefab"], "vending_juggernaut_struct")
        self.assertIn("[Cost: ", C.hint_text(m))

    def test_validate_catches_mistakes(self):
        d = {"project": "x", "machines": []}
        good = C.new_machine(d, "perk", "headhunter", pos=[0, 0, 0])
        d["machines"].append(good)
        self.assertFalse([t for lv, t in C.validate(d) if lv == "bad"])
        for field, val in (("bo7_model", "zm_outbreak_machine_arc_discharge"), ("glow", "pink"), ("price", -5),
                           ("perk", "not_a_perk"), ("fx", "fireworks"), ("sound", "bad alias!")):
            bad = copy.deepcopy(d)
            bad["machines"][0][field] = val
            self.assertTrue([t for lv, t in C.validate(bad) if lv == "bad"], field)
        dup = copy.deepcopy(d)
        dup["machines"].append(copy.deepcopy(good))
        self.assertTrue([t for lv, t in C.validate(dup) if lv == "bad"])

    def test_import_apply_keeps_the_same_rows(self):
        """design from a real project -> apply into a sandbox copy -> map_import.machine_rows unchanged"""
        for key in KEYS:
            md = sandbox_maps(key)
            orig = C.load_json(os.path.join(md, key + ".json"))
            # a start-room map: the design holds the BO3 truth values (what the start room builds with), so compare
            # the rows WITH the truth file applied (as the start-room cut does: import.startroom.bo3.file)
            sr = C.startroom_maps().get(key)
            tfile = os.path.join(md, sr[1]) if sr and sr[1] else None

            def rows(p):
                p = copy.deepcopy(p)
                if tfile:
                    p.setdefault("import", {})["startroom"] = {"bo3": {"file": tfile}}
                return [r for r in MI.machine_rows(p) if r.startswith("perk")]
            rows0 = rows(orig)
            d = C.design_from_project(key, orig)
            self.assertEqual(len(d["machines"]), len(orig.get("perks", [])), key)
            res = C.apply(d, write_truth=True, log=lambda t: None, maps_dir=md)
            new = C.load_json(os.path.join(md, key + ".json"))
            self.assertTrue(all(p.get("from") == C.FROM_TAG for p in new["perks"]), key)
            rows1 = rows(new)
            # the only allowed change: a perk the importer could only FALLBACK (e.g. BO3 Deadshot -> second_wind) now
            # sells the tool's BO7 stock twin (Deadshot -> headhunter); every other field stays the same
            B = MI._play_mod()
            pn = B.perk_names()
            fb = {pk.get("name") for pk in orig.get("perks", [])
                  if B.resolve_perk(pk.get("name"), pk.get("perk"), pn, warn=lambda t: None)[1] == "FALLBACK"}
            self.assertEqual(len(rows0), len(rows1), key)
            for a, b in zip(rows0, rows1):
                fa, fb_ = a.split(","), b.split(",")
                if fa[8] in fb:
                    fa[1] = fb_[1] = "x"
                self.assertEqual(fa, fb_, key)
            self.assertTrue(res["backups"])

    def test_random_machine_row(self):
        key = KEYS[0]
        md = sandbox_maps(key)
        proj = C.load_json(os.path.join(md, key + ".json"))
        d = C.design_from_project(key, proj)
        p0 = d["machines"][0]["pos"]
        m = C.new_machine(d, "random", pos=[p0[0] + 80, p0[1], p0[2]])
        m.update(pool=["headhunter", "phd_flopper"], sound="zmb_test_alias", hint="Der Wunderfizz")
        d["machines"].append(m)
        C.apply(d, log=lambda t: None, maps_dir=md)
        rows = MI.machine_rows(C.load_json(os.path.join(md, key + ".json")))
        rnd = [r for r in rows if r.startswith("perk,rnd,")]
        self.assertEqual(len(rnd), 1)
        f = rnd[0].split(",")
        self.assertEqual(len(f), 14)
        self.assertEqual(f[2], "1500")
        self.assertEqual(f[7], C.RANDOM_BO7_MODEL)
        self.assertEqual(f[8], "Der Wunderfizz")
        self.assertEqual(f[13], "zmb_test_alias")
        self.assertTrue(re.fullmatch(r"\d+\|\d+", f[12]), f[12])
        # moving / removing: the record of a deleted imported machine goes away
        d["removed_src"] = [d["machines"][1]["src_id"]]
        del d["machines"][1]
        C.apply(d, log=lambda t: None, maps_dir=md)
        self.assertEqual(len(C.load_json(os.path.join(md, key + ".json"))["perks"]), len(d["machines"]))

    def test_loader_template_random_perk_kronos_rules(self):
        src = rd(TOOLS, "map_import.py")
        self.assertIn("gp_@KEY@_ip_perkrnd()", src)
        body = src[src.index("gp_@KEY@_ip_perkrnd()\n{"):]
        body = body[:body.index("\n}\n")]
        self.assertFalse(re.search(r"[^\w.\"]0[^\w.\"]", body), "literal 0 in ip_perkrnd")
        self.assertIn('self.gp_@KEY@_mf[1] == "rnd"', src)

    def test_missing_model_gets_bo7s_own_machine(self):
        """12-04: juggernog_on and all Stamin-Up / Speed Cola names are not models on live Ashes = invisible machines"""
        src = rd(TOOLS, "map_import.py")
        i = src.index("\ngp_@KEY@_ip_mlook()")
        fn = src[i:src.index("\n}\n", i)]
        self.assertLess(fn.index("modelexists("), fn.index("spawnscriptable("))
        self.assertIn('setscriptablepartstate("base", "power_on")', fn)
        self.assertNotIn("setmodel(level.gp_@KEY@_ip_f[7])", src)
        self.assertIn(C.DEFAULT_BO7_MODEL, C.NOT_A_MODEL_ON["zm_sat_firefly"])
        m = C.new_machine({"project": "x", "machines": []}, "stock", stock="Speed Cola", pos=[0, 0, 0])
        self.assertEqual(m["bo7_model"], "t10_zm_machine_speed_cola")

    def test_bo3_export(self):
        key = KEYS[0]
        d = C.design_from_project(key)
        d["machines"].append(C.new_machine(d, "random", pos=list(d["machines"][0]["pos"])))
        d["machines"].append(C.new_machine(d, "stock", stock="Juggernog", pos=list(d["machines"][0]["pos"])))
        d["machines"][0]["bo3"]["fx"] = "fire/fx_fire_sm"
        rep = C.export_bo3(d, compile_check=os.path.isfile(C.ACTS), log=lambda t: None)
        self.assertTrue(rep["ok"], rep["checks"])
        root = rep["out"]
        allm = rd(root, "map_source", "_prefabs", "blackwing", "perk_machines", key, "all_%s.map" % key)
        self.assertEqual(allm.count('"misc_prefab"'), len(d["machines"]))
        stock = rd(root, "map_source", rep["machines"][-1]["prefab"])
        self.assertIn("vending_juggernaut_struct", stock)
        self.assertNotIn("bw_perk_vend\"", stock)
        rnd = rd(root, "map_source", rep["machines"][-2]["prefab"])
        self.assertIn('"script_noteworthy" "random"', rnd)
        self.assertIn('"classname" "light"', rnd)
        gsc = rd(root, "scripts", "zm", "zm_bw_perk_machines.gsc")
        self.assertIn("zm_bw_perks::buy_id", gsc)
        self.assertIn('#precache( "fx", "fire/fx_fire_sm" );', gsc)
        zone = rd(root, "zone", "zm_bw_perk_machines.zone")
        self.assertIn("scriptparsetree,scripts/zm/zm_bw_perk_machines.gsc", zone)
        self.assertIn("fx,fire/fx_fire_sm", zone)
        for f in ("README.txt", "owner_sheet_patch.json", "report.json", os.path.join("sound", "aliases", "zm_bw_perk_machines.csv")):
            self.assertTrue(os.path.isfile(os.path.join(root, f)), f)
        if os.path.isfile(C.ACTS):
            self.assertIn(("acts gscc -g bo3 compiles", True), [tuple(c) for c in rep["checks"]])

    def test_build_command_goes_to_staging(self):
        key = KEYS[0]
        d = C.design_from_project(key)
        ok, cmd, _ = C.build_bo7(d, dry=True, log=lambda t: None)
        self.assertTrue(ok)
        joined = " ".join(cmd)
        self.assertIn(os.environ["BW_PERK_MACHINES_STAGING"], joined)
        self.assertNotIn("kronos\\mods", joined.lower().replace("/", "\\"))
        if C.startroom_maps().get(key):
            self.assertIn("--keep-built", cmd)
        ok, cmd, _ = C.build_bo7(d, full=True, dry=True, log=lambda t: None)
        self.assertIn("map_import.py", cmd[2])


WORK_SR = r"D:\zm_bo7_staging\startroom_work\imp_mustafar_start_zm_sat_mantis"


class Build(unittest.TestCase):
    """the real importer build (+ acts compile, GetZero 0) of the built Mustafar start room with a random machine and a
    buy sound added - in the sandbox (~20 s). Skipped when that work project is not there."""

    def test_start_room_pack_with_random_machine_compiles(self):
        src = os.path.join(WORK_SR, "project_imp_startroom.json")
        if not os.path.isfile(src):
            self.skipTest("no built Mustafar start room work project")
        import subprocess
        wd = os.path.join(SANDBOX, "build_sr")
        os.makedirs(wd, exist_ok=True)
        p = C.load_json(src)
        pk = dict(p["perks"][0])
        pk.update(id="pmm_t1", perk="wunderfizz", name="Der Wunderfizz", random=True, pool=["headhunter", "phd_flopper"],
                  sound="zmb_test_alias", price=1500, glow="purple", bo7_model=C.RANDOM_BO7_MODEL)
        pk["pos"] = [pk["pos"][0] + 90, pk["pos"][1], pk["pos"][2]]
        p["perks"].append(pk)
        tp = os.path.join(wd, "project_imp_startroom.json")
        C.dump_json(p, tp)
        if os.path.isfile(os.path.join(WORK_SR, "plan.json")):
            shutil.copy2(os.path.join(WORK_SR, "plan.json"), os.path.join(wd, "imp_startroom_plan.json"))
        side = os.path.join(C.MAPS_DIR, "imp_startroom_plan.json")      # the importer writes its plan here too
        had = os.path.isfile(side)
        try:
            r = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "map_import.py"), "build", tp, "--mod-dir",
                                os.path.join(wd, "mod")], capture_output=True, text=True, cwd=os.path.dirname(TOOLS))
        finally:
            if not had and os.path.isfile(side):
                os.remove(side)
        out = r.stdout + r.stderr
        self.assertIn("BUILD OK", out, out[-2000:])
        self.assertRegex(out, r"compile OK .*GetZero=0")
        gsc = rd(wd, "mod", "scripts", "zm_blackwing_import_imp_startroom.gsc")
        self.assertIn('"perk,rnd,1500,', gsc)
        self.assertIn("gp_imp_startroom_ip_perkrnd()", gsc)


class Gui(unittest.TestCase):
    def test_window_opens_and_edits(self):
        try:
            import tkinter as tk
            root = tk.Tk()
        except Exception as ex:  # noqa: BLE001
            self.skipTest("no Tk: %s" % ex)
        root.withdraw()
        import importlib.util
        spec = importlib.util.spec_from_file_location("pmm", os.path.join(TOOLS, "perk_machine_maker.pyw"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        try:
            app = mod.App(root, KEYS[0])
            root.update()
            n = len(app.d["machines"])
            app.add("random")
            self.assertEqual(len(app.d["machines"]), n + 1)
            app.vars["price"].set("2500")
            self.assertEqual(app.d["machines"][-1]["price"], 2500)
            app.vars["glow"].set("green")
            self.assertEqual(app.d["machines"][-1]["glow"], "green")
            app.turn(90)
            app.pick(0)
            app.vars["perk_txt"].set("Headhunter  (headhunter)")
            root.update()
            self.assertEqual(app.d["machines"][0]["perk"], "headhunter")
            self.assertFalse([t for lv, t in app.check() if lv == "bad"])
            app.dirty = False
        finally:
            root.destroy()


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(SANDBOX, ignore_errors=True)
