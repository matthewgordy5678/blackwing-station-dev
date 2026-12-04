"""Tests for the 12-01 EE Maker upgrade (claude-ee-anymap): our Easter egg on ANY map beside the map's own quest
(coexist start gate, stock quest spots = occupied, red markers) and BO3-style SONG Easter eggs (hidden items ->
song), in ee_core, the BO7 runner (staged D:\\zm_bo7_staging\\ee_anymap\\ until installed), the BO3 export and the
EE Maker window.

Offline only: the real data\\ee files are read, never written (the window's save is switched off in the GUI test).
Run: py -3.12 tests\\test_ee_anymap.py
"""
import copy
import hashlib
import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)

import ee_core as E  # noqa: E402
import ee_bo3_export as X3  # noqa: E402
import map_ee_steps as ES  # noqa: E402

STAGED_RUNNER = r"D:\zm_bo7_staging\ee_anymap\zm_blackwing_ee_runner.gsc"
HAVE_ACTS = bool(E.acts_exe())


def runner_path():
    """the installed runner once it has the song code, else the staged one"""
    try:
        with open(E.RUNNER, encoding="utf-8") as fh:
            if "bwg_loop" in fh.read():
                return E.RUNNER
    except OSError:
        pass
    return STAGED_RUNNER


def md5s():
    out = {}
    for m in E.list_maps():
        with open(E.path_of(m), "rb") as fh:
            out[m] = hashlib.md5(fh.read()).hexdigest()
    return out


def song_ee(map_key="zm_sat_scarab"):
    d = E.new_ee_any(map_key)
    g = E.new_song(1, map_key, [100.0, 200.0, 0.0])
    g2 = E.new_song(2, map_key, [900.0, 200.0, 0.0])
    g2.update(activate="shoot", ordered=True, reset="wrong_order", repeat=True, cooldown_s=60, music="off")
    g2["items"][0]["model"] = "decor_wooden_radio_old_01"
    d["songs"] = [g, g2]
    d["steps"][0].update(trigger="song", song="song1")
    return d


class AnyMap(unittest.TestCase):
    def test_old_data_unchanged(self):
        before = md5s()
        for m in E.list_maps():
            d = E.load(m)
            r = E.rows_of(d)
            self.assertNotIn("co", r)
            self.assertNotIn("ng", r)
            for k, v in r.items():
                if re.fullmatch(r"s\d+", k):
                    self.assertEqual(len(v.split("|")), 15)
                    self.assertTrue(v.endswith("|-"))
            self.assertFalse([t for lv, t in E.problems(d) if lv == "error"], m)
        self.assertEqual(before, md5s())

    def test_new_ee_any(self):
        d = E.new_ee_any("zm_sat_hornet")
        self.assertTrue(d["coexist"]["stock_ee"])
        self.assertEqual(d["steps"][0]["colour"], "red")
        d2 = E.new_ee_any("zm_my_custom_map")
        self.assertNotIn("coexist", d2)
        self.assertEqual(d2["steps"][0]["colour"], "yellow")
        self.assertTrue(E.has_stock_ee("zm_zod") and E.has_stock_ee("zm_sat_firefly"))
        self.assertFalse(E.has_stock_ee("zm_my_custom_map"))
        self.assertNotIn("coexist", E.new_ee("zm_sat_hornet"))     # normalize() base unchanged

    def test_coexist_checks(self):
        d = E.new_ee_any("zm_sat_ruby")
        d["coexist"]["start"] = "round"
        self.assertTrue(any(lv == "error" and "start round" in t for lv, t in E.problems(d)))
        d["coexist"].update(start="after_stock", start_round=8, stock_flag="")
        txt = " ".join(t for _lv, t in E.problems(d))
        self.assertIn("bw_ee_stock_done", txt)
        self.assertEqual(E.song_rows(d)["co"], "after_stock|8|-|1")
        d["coexist"]["start"] = "bogus"
        self.assertTrue(any(lv == "error" and "coexist: start" in t for lv, t in E.problems(d)))

    def test_stock_spots_and_overlap(self):
        sp = E.stock_spots("zm_sat_ruby")
        self.assertTrue(any("mq" in s["name"] or "sq_" in s["name"] for s in sp), sp)
        d = E.new_ee_any("zm_sat_ruby")
        d["steps"][0]["pos"] = list(sp[0]["pos"])
        self.assertTrue(any("own quest spot" in t for _lv, t in E.problems(d)))
        d["steps"][0]["colour"] = "yellow"
        self.assertTrue(any("yellow markers" in t for _lv, t in E.problems(d)))

    def test_add_stock_spot_tempfile(self):
        old = E.STOCK_SPOTS_FILE
        td = tempfile.mkdtemp()
        try:
            E.STOCK_SPOTS_FILE = os.path.join(td, "spots.json")
            E.add_stock_spot("zm_test_map", "radio 1", [1, 2, 3])
            self.assertEqual([s["name"] for s in E.stock_spots("zm_test_map", refresh=True)], ["radio 1"])
        finally:
            E.STOCK_SPOTS_FILE = old
            E._stock_cache.pop("zm_test_map", None)


class Songs(unittest.TestCase):
    def test_song_rows(self):
        d = song_ee()
        r = E.rows_of(d)
        self.assertEqual(r["ng"], "2")
        f = r["g1"].split("|")
        self.assertEqual(len(f), 20)
        self.assertEqual(f[0], "song1")
        self.assertEqual(f[10], "mus_scarab_phonography_sams_dream")     # the map's own song alias
        self.assertEqual(f[19], "3")
        self.assertEqual(len(r["g1i1"].split("|")), 4)
        self.assertEqual(r["g2i1"].split("|")[2], "decor_wooden_radio_old_01")
        g2 = r["g2"].split("|")
        self.assertEqual((g2[2], g2[5], g2[6], g2[7], g2[11]), ("shoot", "1", "wrong_order", "1", "off"))
        self.assertEqual(r["s1"].split("|")[14], "song1")

    def test_song_checks(self):
        d = song_ee()
        self.assertFalse([t for lv, t in E.problems(d) if lv == "error"], E.problems(d))
        bad = copy.deepcopy(d)
        bad["songs"][0]["items"] = []
        bad["songs"][1]["activate"] = "lick"
        bad["songs"][1]["id"] = "song1"
        bad["steps"][0]["song"] = "nope"
        errs = " ".join(t for lv, t in E.problems(bad) if lv == "error")
        for frag in ("at least one item", "activate must be", "id used twice", "song 'nope' does not exist"):
            self.assertIn(frag, errs)
        w = copy.deepcopy(d)
        w["songs"][0]["alias"] = "mus_ruby_rocket"
        self.assertTrue(any("only loaded on zm_sat_ruby" in t for _lv, t in E.problems(w)))
        w["songs"][0]["audio_file"] = r"C:\no\such.ogg"
        self.assertTrue(any("not found" in t for _lv, t in E.problems(w)))

    def test_songs_only_ee(self):
        d = song_ee()
        d["steps"] = []
        self.assertFalse(any("no steps" in t for _lv, t in E.problems(d)))
        d["songs"] = []
        self.assertTrue(any("no steps" in t for lv, t in E.problems(d) if lv == "error"))

    def test_song_step_without_songs_is_warn(self):
        d = E.new_ee("zm_x")
        d["steps"][0]["trigger"] = "song"
        pr = E.problems(d)
        self.assertTrue(any(lv == "warn" and "finishes at once" in t for lv, t in pr))

    def test_props_and_aliases(self):
        props = [n for n, _s in E.song_props("zm_sat_scarab")]
        self.assertTrue(props)
        for n in props:
            self.assertIn(E.model_on_map(n, "zm_sat_scarab"), ("zone", "known"))
        self.assertEqual(E.song_aliases("zm_sat_ruby")[0][0], "mus_ruby_rocket")
        self.assertEqual(E.default_song_alias("zm_unknown"), "eqp_fug_mus_mary_paris_dance_mix_17s")

    def test_map_ee_steps_passthrough(self):
        self.assertIn("song", ES.NO_SPOT)
        self.assertIn("song", [i["trigger"] for i in ES.icons()])


class Runner(unittest.TestCase):
    def setUp(self):
        self.path = runner_path()
        if not os.path.isfile(self.path):
            self.skipTest("runner not staged / installed")
        with open(self.path, encoding="utf-8") as fh:
            self.t = fh.read()

    def test_reads_every_song_field(self):
        self.assertIn('bwe_get("ng")', self.t)
        self.assertIn('bwe_fld(level.bwe_f, 19)', self.t)            # g row: 20 fields
        self.assertIn('level.bwe_st.song = bwe_fld(level.bwe_f, 14)', self.t)
        for fn in ("bwg_loop", "bwg_tick", "bwg_found", "bwg_play", "bwg_reset", "bwg_shot", "bwe_gate", "bwg_played"):
            self.assertRegex(self.t, r"(?m)^%s\(" % fn)

    def test_kronos_rules(self):
        code = re.sub(r"//[^\n]*", "", self.t)
        self.assertNotRegex(code, r"\bfalse\b|\btrue\b|\bforeach\b")
        self.assertNotRegex(code, r"\[[^\]\n]+,[^\]\n]*\]\s*;")     # no array literals
        self.assertNotRegex(re.sub(r"\([^()]*\)", "", code), r"=\s*0\s*;")

    def test_alongside_only(self):
        """never touches a stock flag / trigger: no flag:: calls, no getent / notify into the map"""
        code = re.sub(r"//[^\n]*", "", self.t)
        self.assertNotRegex(code, r"flag::|getent\s*\(|getentarray\s*\(|level notify")

    def test_compiles(self):
        res = E.compile_check(self.path)
        self.assertTrue(all(ok for ok, _t in res), res)

    def test_data_gsc_with_songs_compiles(self):
        d = song_ee()
        td = tempfile.mkdtemp()
        p = os.path.join(td, E.DATA_GSC_NAME)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(E.data_gsc([d]))
        res = E.compile_check(p)
        self.assertTrue(all(ok for ok, _t in res), res)


class BO3(unittest.TestCase):
    def test_export_songs(self):
        d = song_ee("zm_giant")
        d["frame"] = {"mode": "anchor", "anchor": [0, 0, 0], "yaw": 0, "follow": "-", "bo3_anchor": [100, 200, 0]}
        d["coexist"] = {"stock_ee": True, "start": "after_stock", "start_round": 10, "stock_flag": "power_on"}
        d["songs"][1]["items"][1]["bo3_model"] = "p7_zm_teddybear"
        td = tempfile.mkdtemp()
        rc = X3.export_ee(d, td, "test", compile_check=HAVE_ACTS)
        self.assertEqual(rc, 0, X3.RESULT["checks"])
        with open(os.path.join(td, "scripts", "zm", "zm_bw_ee.gsc"), encoding="utf-8") as fh:
            gsc = fh.read()
        self.assertEqual(len(re.findall(r"^    song\(", gsc, re.M)), 2)
        self.assertEqual(len(re.findall(r"^    song_item\(", gsc, re.M)), 6)
        self.assertIn('coexist("after_stock", 10, "power_on");', gsc)
        self.assertIn('case "song":', gsc)
        self.assertIn('"zmb_outbreak_song"', gsc)          # the owner's song alias
        self.assertNotIn("@BO3_SONG_MODEL@", gsc)
        with open(os.path.join(td, "zone", "zm_bw_ee.zone"), encoding="utf-8") as fh:
            zone = fh.read()
        for m in ("p7_zm_der_handheld_radio", "p7_crate_plastic_tech_02", "p7_zm_teddybear"):
            self.assertIn("xmodel," + m, zone)
        with open(os.path.join(td, "bo3_ee_report.json"), encoding="utf-8") as fh:
            report = json.load(fh)
        self.assertTrue(any(p["kind"] == "song" for p in report["parts"]))


class Window(unittest.TestCase):
    def test_gui_smoke(self):
        try:
            import tkinter as tk
            root = tk.Tk()
        except Exception as e:  # noqa: BLE001
            self.skipTest("no Tk: %s" % e)
        before = md5s()
        spec = importlib.util.spec_from_file_location("ee_maker_t", os.path.join(TOOLS, "ee_maker.pyw"))
        M = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(M)
        saved = []
        M.App.save = lambda self, quiet=False: saved.append(1) or True       # never write data\ee
        app = M.App(root)
        root.update()
        try:
            app.open_map("zm_sat_ruby")
            app.add_song()
            g = app._song()
            self.assertEqual(len(g["items"]), 3)

            class Ev:
                x, y = 300, 300
            app.mode_v.set(app.PLACE_MODES[2])
            app.map_click(Ev())
            self.assertEqual(len(g["items"]), 4)
            app.gv["activate"].set("melee")
            self.assertEqual(g["activate"], "melee")
            app.cv_["start"].set("round")
            app.cv_["round"].set("4")
            self.assertEqual(app.d["coexist"]["start_round"], 4)
            app.sv["trigger"].set("song")
            app.sv["song"].set(g["id"])
            self.assertEqual(app.d["steps"][app.cur].get("song"), g["id"])
            app.draw_map()
            app.check()
            self.assertIn("no errors", app.log.get("1.0", "end"))
        finally:
            app.dirty = False
            root.destroy()
        self.assertEqual(before, md5s())


if __name__ == "__main__":
    unittest.main(verbosity=1)
