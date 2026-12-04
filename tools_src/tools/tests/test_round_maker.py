"""Round Maker tests (claude-round-maker, 12-01). Run: py -3.12 tools\\tests\\test_round_maker.py
Sandbox: a copy of the data (rounds / enemies / map zombie settings), stage + BO3 export into temp folders.
The real mod, the real data and D:\\zm_bo7_staging are never written. The compile test uses the real acts.exe when there."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WB_REAL = os.path.dirname(TOOLS)
SANDBOX = tempfile.mkdtemp(prefix="bw_roundmaker_test_")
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


def setUpModule():
    """Restore this module's temp-only paths after other suites change shared env vars."""
    os.environ["BW_ROUNDS_WORKBENCH"] = WB
    os.environ["BW_ROUNDS_STAGE"] = os.path.join(SANDBOX, "stage")
    os.environ["BW_BO3_EXPORT_OUT"] = os.path.join(SANDBOX, "bo3")
    # round_build snapshots these values at import time, while export roots are read dynamically.
    R.WORKBENCH = WB
    R.DATA_JSON = os.path.join(WB, "data", "rounds", "rounds.json")
    R.ENEMIES_JSON = os.path.join(WB, "data", "enemies", "enemies.json")
    R.MZS_JSON = os.path.join(WB, "data", "map_zombie_settings.json")
    R.STAGE_ROOT = os.path.join(SANDBOX, "stage")


def fresh():
    d = R.seed_data()
    m = R.apply_preset(R.default_settings(), "bo3_classic")
    m["title"] = "Mustafar"
    m["max_alive"] = 32
    d["maps"]["imp_mustafar"] = m
    d["maps"]["imp_harvest"] = {"title": "Harvest", "use_all": True}
    return d


class T(unittest.TestCase):
    def test_01_bo3_count_formula(self):
        s = R.default_settings()
        self.assertEqual(R.count_at(s, 1, 1), 6)       # BO3 solo round 1
        self.assertEqual(R.count_at(s, 2, 1), 8)
        self.assertEqual(R.count_at(s, 5, 1), 24)
        self.assertEqual(R.count_at(s, 10, 1), 33)
        self.assertEqual(R.count_at(s, 1, 2), 7)
        self.assertGreater(R.count_at(s, 20, 4), R.count_at(s, 20, 1))
        s["count"]["mode"] = "stock"
        self.assertIsNone(R.count_at(s, 3, 1))

    def test_02_bo3_health_formula(self):
        s = R.default_settings()
        self.assertEqual(R.health_at(s, 1), 150)
        self.assertEqual(R.health_at(s, 9), 950)
        self.assertEqual(R.health_at(s, 10), 1045)
        self.assertEqual(R.health_at(s, 11), 1149)
        s["health"]["cap"] = 5000
        self.assertEqual(R.health_at(s, 80), 5000)
        s["health"]["cap"] = 0
        self.assertLessEqual(R.health_at(s, 400), R.INT_MAX)

    def test_03_custom_tables_extend(self):
        s = R.default_settings()
        s["count"].update({"mode": "custom", "custom": [5, 10, 15], "custom_per_player_pct": 50})
        self.assertEqual(R.count_at(s, 2, 1), 10)
        self.assertEqual(R.count_at(s, 5, 1), 25)        # +5 a round past the table
        self.assertEqual(R.count_at(s, 2, 3), 20)        # +50 % per extra player
        s["health"].update({"mode": "custom", "custom": [100, 200], "mult_pct": 150})
        self.assertEqual(R.health_at(s, 2), 200)
        self.assertEqual(R.health_at(s, 3), 300)

    def test_04_speed_mixes(self):
        s = R.default_settings()
        for rn in range(1, 40):
            m = R.speed_mix(s, rn)
            self.assertEqual(sum(m), 100, rn)
        self.assertGreater(R.speed_mix(s, 1)[0], 80)       # BO3 round 1: walkers
        self.assertEqual(R.speed_mix(s, 18)[2], 100)       # BO3 round 18: all sprint
        s["speed"].update({"mode": "thresholds", "run_from": 3, "sprint_from": 6, "super_from": 10, "blend": 2})
        self.assertEqual(R.speed_mix(s, 1), (100, 0, 0, 0))
        self.assertEqual(R.speed_mix(s, 20), (0, 0, 0, 100))
        for rn in range(1, 25):
            self.assertEqual(sum(R.speed_mix(s, rn)), 100)
        rows = R.speed_rows(s, 30)
        self.assertEqual(rows[0][0], 1)
        self.assertEqual(len(rows), len({r[1:] for r in rows}))

    def test_05_presets_valid(self):
        for name in R.PRESET_ORDER:
            d = fresh()
            d["all"] = R.apply_preset(d["all"], name)
            errs = [p for p in R.validate(d) if p[0] == "error"]
            self.assertEqual(errs, [], name)
            self.assertEqual(d["all"]["preset"], name)
        e, h = R.apply_preset(R.default_settings(), "easy"), R.apply_preset(R.default_settings(), "insane")
        self.assertLess(R.count_at(e, 15), R.count_at(h, 15))
        self.assertLess(R.health_at(e, 15), R.health_at(h, 15))

    def test_06_check_catches_bad_values(self):
        d = fresh()
        d["all"]["max_alive"] = 80
        d["maps"]["imp_mustafar"]["spawn_delay_pct"] = 10
        d["maps"]["harvest"] = R._merge(R.default_settings(), {"special_rounds": [
            {"id": "droids", "name": "X", "every": 5, "first": 5, "mix": {"b1_droid": 100}, "specials": 3, "zombies_pct": 100},
            {"id": "bad", "name": "Y", "every": 5, "first": 5, "mix": {"no_such_enemy": 1}, "specials": 1}]})
        msgs = [(lv, w, t) for lv, w, t in R.validate(d)]
        txt = "\n".join("%s %s %s" % m for m in msgs)
        self.assertIn("max alive must be", txt)
        self.assertIn("spawn delay 25..400", txt)
        self.assertIn("owner rule", txt)
        self.assertIn("unknown Enemy Maker id 'no_such_enemy'", txt)
        d = fresh()
        d["budget"]["map_base"] = 600
        d["all"]["max_alive"] = 56
        self.assertTrue(any("entity budget" in t and lv == "error" for lv, _w, t in R.validate(d)))

    def test_07_gsc_block(self):
        d = fresh()
        d["enabled"] = True
        d["maps"]["imp_mustafar"]["special_rounds"] = [
            {"id": "dog_round", "name": "DOG ROUND", "every": 5, "first": 5, "mix": {"ravager_hound": 100}, "specials": 8,
             "zombies_pct": 0, "text": "dogs", "theme": "any"}]
        blk = R.gsc_block(d)
        self.assertIn("level.bw_rm_on = 1;", blk)
        self.assertIn('"*|0"', blk)
        self.assertIn('"imp_mustafar|1"', blk)
        self.assertIn('"imp_harvest|0"', blk)                 # use_all shares the All maps profile
        code = re.sub(r'"[^"\n]*"', '""', blk)
        self.assertNotRegex(code, r"(?<![\w.])0(?![\w.])")    # no literal zero outside strings
        srs = [l for l in blk.splitlines() if "bw_rm_srs" in l]
        self.assertEqual(len(srs), 1)
        self.assertEqual(len(srs[0].split('"')[1].split("|")), 15)
        r1 = [l for l in blk.splitlines() if '"0|1|' in l][0]
        self.assertIn('"0|1|6|7|', r1)
        self.assertIn('level.bw_rm_on = int("0");', R.gsc_block(fresh()))

    def test_08_template_and_compile(self):
        R.save(fresh())
        text = R.gen_enemies_gsc()
        self.assertIn("bw_rm_main()", text)
        self.assertNotIn("@RMDATA@", text)
        self.assertNotIn("@DATA@", text)
        self.assertIn("level thread bw_rm_main();", text)
        self.assertIn("zm_round_logic::function_895fdc21ab019efe", text)
        self.assertIn("level.bw_rm_cap", text)
        acts = R._acts()
        if not acts or not os.path.isfile(acts):
            self.skipTest("acts.exe not on this PC")
        for enabled in (False, True):
            d = fresh()
            d["enabled"] = enabled
            R.save(d)
            p = os.path.join(SANDBOX, "zm_blackwing_enemies_%d.gsc" % enabled)
            with open(p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(R.gen_enemies_gsc())
            ok, det = R.compile_one(p, os.path.join(SANDBOX, "work_%d" % enabled))
            self.assertTrue(ok, det)
            self.assertIn("GetZero 0", det)

    def test_09_quick_build_stages_only(self):
        R.save(fresh())
        res = R.build(full=False, log=lambda m: None)
        stage = os.environ["BW_ROUNDS_STAGE"]
        self.assertTrue(os.path.isfile(os.path.join(stage, "gsc_src", "zm_blackwing_enemies.gsc")))
        self.assertTrue(os.path.isfile(os.path.join(stage, "README_INSTALL.txt")))
        if res["ok"] is False:
            self.assertTrue(any(s["ok"] is None for s in res["steps"]) or res["ok"], res["steps"])

    def test_10_bo3_export(self):
        d = fresh()
        d["maps"]["imp_mustafar"]["special_rounds"] = [
            {"id": "dog_round", "name": "DOG ROUND", "every": 5, "first": 5, "mix": {"ravager_hound": 100}, "specials": 8,
             "zombies_pct": 0}]
        out = R.bo3_export(d, log=lambda m: None)
        self.assertTrue(out.startswith(os.environ["BW_BO3_EXPORT_OUT"]))
        with open(os.path.join(out, "scripts", "zm", "zm_bw_rounds.gsc"), encoding="utf-8") as fh:
            g = fh.read()
        for need in ("REGISTER_SYSTEM_EX", "level.max_zombie_func = &max_zombies", "level.zombie_health",
                     "level.zombie_ai_limit", "zombie_spawn_delay", "zombie_score_start_", "level.next_dog_round",
                     '"zm_battlefront_mustafar"', '"DOG ROUND", 5, 5, 0, "", 8, 0, 1', "#namespace zm_bw_rounds;"):
            self.assertIn(need, g)
        self.assertEqual(g.count("{"), g.count("}"))
        self.assertTrue(os.path.isfile(os.path.join(out, "README.md")))

    def test_11_gui_smoke(self):
        exe = sys.executable
        r = subprocess.run([exe, os.path.join(TOOLS, "round_maker.pyw"), "--smoke"], capture_output=True, text=True,
                           timeout=120, env=dict(os.environ))
        self.assertIn("SMOKE OK", r.stdout + r.stderr, r.stderr[-1500:])

    def test_12_registry(self):
        with open(os.path.join(TOOLS, "registry", "round_maker.json"), encoding="utf-8") as fh:
            reg = json.load(fh)
        self.assertEqual(reg["script"], "tools\\round_maker.pyw")
        self.assertTrue(os.path.isfile(os.path.join(WB_REAL, reg["icon"])))


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(SANDBOX, ignore_errors=True)
