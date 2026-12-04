"""Tests for the GobbleGum Maker + EE Maker BO3 targets (tools/gum_bo3_export.py, tools/ee_bo3_export.py,
map_ee_steps.export_bo3), 12-01.

    py -3.12 -m unittest tools/tests/test_bo3_gums_ee.py -v      (from blackwing_bo7_prototype)

Structure / parse checks only, every output in a temp folder. The BO3 linker is NOT run; no BO3 install, usermap or
mod is touched; the BO7 mod and data files are only read. The acts gscc -g bo3 compile runs when acts.exe exists.
"""
import copy
import contextlib
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROTO = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
import gum_core as C  # noqa: E402
import ee_core as E  # noqa: E402
import gum_bo3_export as G3  # noqa: E402
import ee_bo3_export as X3  # noqa: E402
from bo3_gums_ee import common as B  # noqa: E402

HAVE_ACTS = B.acts_exe() is not None


def _md5(p):
    with open(p, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


def quiet(fn, *a, **kw):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **kw)


def functions(gsc):
    """{function name: body} of a T7 GSC file (top-level 'function name(...)' blocks)"""
    out = {}
    for m in re.finditer(r"^function (?:autoexec )?(\w+)\(([^)]*)\)\s*\n\{", gsc, re.M):
        i, depth = m.end(), 1
        while depth and i < len(gsc):
            depth += {"{": 1, "}": -1}.get(gsc[i], 0)
            i += 1
        out[m.group(1)] = gsc[m.end():i - 1]
    return out


class Gums(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.mkdtemp(prefix="bw_gums_bo3_")
        cls.data = C.load()
        cls.gums = [g for g in cls.data["gums"] if g.get("enabled", True)]
        cls.rc = quiet(G3.export, C.GUMS_JSON, cls.td, compile_check=HAVE_ACTS, draw=True)
        cls.result = copy.deepcopy(G3.RESULT)
        cls.gsc = open(os.path.join(cls.td, "scripts", "zm", "zm_bw_gums.gsc"), encoding="utf-8").read()

    def test_export_ok(self):
        self.assertEqual(self.rc, 0, self.result["checks"])
        self.assertTrue(all(c["ok"] for c in self.result["checks"]))

    def test_files(self):
        for p in ("scripts/zm/zm_bw_gums.gsc", "source_data/zm_bw_gums.gdt", "zone/zm_bw_gums.zone", "README.md",
                  "bo3_gums_report.json"):
            self.assertTrue(os.path.isfile(os.path.join(self.td, p)), p)

    def test_every_effect_translated(self):
        self.assertTrue(set(C.EFFECTS) <= set(G3.EFFECT_MAP))
        rep = json.load(open(os.path.join(self.td, "bo3_gums_report.json"), encoding="utf-8"))
        self.assertEqual(len(rep["gums"]), len(self.gums))
        self.assertFalse([g for g in rep["gums"] if g["status"] == "none"])

    def test_rows_match_data(self):
        rows = re.findall(r'^    reg\("([^"]+)", "[^"]*", "([^"]+)", "([^"]+)", ([\d.]+), "([^"]+)", ([\d.]+),', self.gsc, re.M)
        self.assertEqual(len(rows), len(self.gums))
        by = {g["id"]: g for g in self.gums}
        for gid, rar, act, dur, fx, val in rows:
            g = by[gid]
            self.assertEqual((rar, act, fx), (g["rarity"], g["activation"], g["effect"]))
            self.assertEqual(float(dur), float(g.get("duration") or 0))
            self.assertEqual(float(val), float(g.get("value") or 0))

    def test_gsc_structure(self):
        self.assertTrue(B.braces_ok(self.gsc))
        self.assertIn('system::register("zm_bw_gums"', self.gsc)
        self.assertIn("#namespace zm_bw_gums;", self.gsc)
        self.assertNotRegex(self.gsc, r"=\s*\[\]|\bforeach\s*\(|(?m:^#insert)|@[A-Z_]+@")
        fn = functions(self.gsc)
        for name in ("__init__", "__main__", "give_id", "chew_picked", "fire", "instant", "running_think",
                     "zombie_killed", "actor_damage", "player_damage", "dispensers", "cmd_think"):
            self.assertIn(name, fn)
        cases = set(re.findall(r'case "([a-z0-9_]+)":', self.gsc)) | {"damage"}
        self.assertTrue({g["effect"] for g in self.gums} <= cases)
        # every function called with a bare name in this namespace exists
        own = set(fn)
        code = re.sub(r"//[^\n]*", "", re.sub(r'"[^"]*"', '""', self.gsc))
        calls = set(re.findall(r"(?<![\w:.&])(\w+)\(", code))
        known_builtins = {c for c in calls if c[0].isupper()} | {"function", "if", "for", "while", "switch", "wait",
                                                                  "array", "return", "waittill", "endon", "notify",
                                                                  "precache"}
        self.assertFalse(calls - own - known_builtins, calls - own - known_builtins)

    def test_gdt_zone_icons_agree(self):
        gdt = B.parse_gdt(open(os.path.join(self.td, "source_data", "zm_bw_gums.gdt"), encoding="utf-8").read())
        mats = {n for n, (k, _v) in gdt.items() if k == "material"}
        imgs = {n: v for n, (k, v) in gdt.items() if k == "image"}
        want = {"bw_gum_" + g["id"] for g in self.gums}
        self.assertEqual(mats, want)
        self.assertEqual(set(imgs), {"i_" + m for m in want})
        for n, (k, v) in gdt.items():
            if k == "material":
                self.assertEqual(v["colorMap"], "i_" + n)
        for n, v in imgs.items():
            png = v["baseImage"].replace("\\\\", "\\")
            self.assertTrue(os.path.isfile(os.path.join(self.td, png)), png)
        zone = open(os.path.join(self.td, "zone", "zm_bw_gums.zone"), encoding="utf-8").read()
        self.assertIn("scriptparsetree,scripts/zm/zm_bw_gums.gsc", zone)
        self.assertEqual(set(re.findall(r"^material,(\S+)", zone, re.M)), want)
        self.assertEqual(set(re.findall(r'#precache\( "material", "(\w+)" \);', self.gsc)), want)

    def test_icons_are_256_png(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow")
        for g in self.gums:
            with Image.open(os.path.join(self.td, "texture_assets", "bw_gums", "bw_gum_%s.png" % g["id"])) as im:
                self.assertEqual(im.size, (256, 256))

    def test_no_icon_hud(self):
        td = tempfile.mkdtemp(prefix="bw_gums_bo3_noicon_")
        rc = quiet(G3.export, C.GUMS_JSON, td, icons=False, compile_check=False, draw=False)
        self.assertEqual(rc, 0)
        gsc = open(os.path.join(td, "scripts", "zm", "zm_bw_gums.gsc"), encoding="utf-8").read()
        self.assertNotRegex(gsc, r"(?m)^#precache")
        self.assertNotIn("material,", open(os.path.join(td, "zone", "zm_bw_gums.zone"), encoding="utf-8").read())

    def test_partial_powerup_flagged(self):
        g = {"id": "x", "name": "X", "effect": "powerup", "value": C.POWERUPS.index("full_armor"), "activation": "uses"}
        self.assertEqual(G3.translate(g)["status"], "partial")
        g["value"] = C.POWERUPS.index("nuke")
        self.assertEqual(G3.translate(g)["status"], "full")

    def test_errors_block_export(self):
        bad = copy.deepcopy(self.data)
        bad["gums"][0]["effect"] = "teleport"
        td = tempfile.mkdtemp(prefix="bw_gums_bo3_bad_")
        p = os.path.join(td, "gums.json")
        json.dump(bad, open(p, "w", encoding="utf-8"))
        self.assertEqual(quiet(G3.export, p, os.path.join(td, "out"), compile_check=False, draw=False), 1)
        self.assertFalse(os.path.isdir(os.path.join(td, "out", "scripts")))

    @unittest.skipUnless(HAVE_ACTS, "acts.exe")
    def test_acts_bo3_compiled(self):
        self.assertTrue(any(c["check"].startswith("acts gscc") and c["ok"] for c in self.result["checks"]))


class EasterEggs(unittest.TestCase):
    def export(self, ee, src="test", **kw):
        td = tempfile.mkdtemp(prefix="bw_ee_bo3_")
        rc = quiet(X3.export_ee, ee, td, src, compile_check=kw.pop("compile_check", False), **kw)
        gsc = open(os.path.join(td, "scripts", "zm", "zm_bw_ee.gsc"), encoding="utf-8").read() \
            if os.path.isfile(os.path.join(td, "scripts", "zm", "zm_bw_ee.gsc")) else ""
        return rc, td, gsc

    def test_live_data_untouched(self):
        before = {m: _md5(E.path_of(m)) for m in E.list_maps()}
        for m in E.list_maps():
            self.export(E.load(m))
        self.assertEqual(before, {m: _md5(E.path_of(m)) for m in E.list_maps()})

    def test_every_kind_mapped(self):
        self.assertTrue(set(E.TRIGGERS) <= set(X3.TRIGGER_MAP))
        self.assertTrue(set(E.REWARDS) <= set(X3.REWARD_MAP))
        self.assertTrue(set(E.ABILITIES) <= set(X3.ABILITY_MAP))

    def test_firefly_abs_points(self):
        ee = E.load("zm_sat_firefly")
        rc, td, gsc = self.export(ee, compile_check=HAVE_ACTS)
        self.assertEqual(rc, 0, X3.RESULT["checks"])
        rows = re.findall(r'^    step\("([^"]+)", .*?, \(([-\d.]+), ([-\d.]+), ([-\d.]+)\),', gsc, re.M)
        self.assertEqual(len(rows), len(ee["steps"]))
        a3 = ee["frame"]["bo3_anchor"]
        for (sid, x, y, z), s in zip(rows, ee["steps"]):
            self.assertEqual(sid, s["id"])
            self.assertAlmostEqual(float(x), a3[0] + s["pos"][0], places=1)
            self.assertAlmostEqual(float(y), a3[1] + s["pos"][1], places=1)
        self.assertIn('"abs"', gsc)
        self.assertEqual(len(re.findall(r"^    phase\(", gsc, re.M)), len(ee["boss"]["phases"]))
        if HAVE_ACTS:
            self.assertTrue(any(c["check"].startswith("acts gscc") and c["ok"] for c in X3.RESULT["checks"]))

    def test_host_frame_is_relative(self):
        rc, _td, gsc = self.export(E.load("zm_sat_ruby"))
        self.assertEqual(rc, 0)
        self.assertRegex(gsc, r'head\(.*"rel", 0\);')
        self.assertTrue(X3.RESULT["warnings"])

    def test_world_frame_relative_to_step1(self):
        ee = E.new_ee("zm_test")
        ee["steps"] = [dict(E.new_step(1), pos=[1000.0, 2000.0, 50.0]), dict(E.new_step(2), id="s02", pos=[1100.0, 2000.0, 50.0])]
        rc, _td, gsc = self.export(ee)
        self.assertEqual(rc, 0, X3.RESULT["checks"])
        pts = re.findall(r'^    step\("[^"]+", .*?, \(([-\d.]+), ([-\d.]+), ([-\d.]+)\),', gsc, re.M)
        self.assertEqual(pts, [("0", "0", "0"), ("100", "0", "0")])

    def test_all_triggers_rewards_abilities(self):
        ee = E.new_ee("zm_all")
        ee["frame"] = {"mode": "anchor", "anchor": [0, 0, 0], "yaw": 0, "follow": "-", "bo3_anchor": [10, 20, 0]}
        rw = list(E.REWARDS)
        steps = []
        for i, t in enumerate(E.TRIGGERS):
            s = E.new_step(i + 1)
            s.update(trigger=t, seconds=2 if t in ("survive", "auto") else 0, count=2 if t in ("kill", "shoot") else 1,
                     reward={"kind": rw[i % len(rw)], "value": "full_ammo" if rw[i % len(rw)] == "powerup" else "100"},
                     item="item%d" % i, needs=("item%d" % (i - 1)) if i else "")
            steps.append(s)
        ee["steps"] = steps
        b = E.new_boss()
        b["phases"] = [dict(b["phases"][0], health_pct=100 - k * 20, ability=ab) for k, ab in enumerate(E.ABILITIES)]
        ee["boss"] = b
        rc, td, gsc = self.export(ee, compile_check=HAVE_ACTS)
        self.assertEqual(rc, 0, X3.RESULT["checks"])
        self.assertFalse(X3.RESULT["untranslated"])
        cases = set(re.findall(r'case "([a-z_]+)":', gsc)) | {"interact", "none", "summon"}
        self.assertTrue(set(E.TRIGGERS) <= cases)
        self.assertTrue(set(E.REWARDS) <= cases)
        self.assertTrue(set(E.ABILITIES) <= cases)
        self.assertTrue(B.braces_ok(gsc))
        self.assertNotRegex(gsc, r"=\s*\[\]|\bforeach\s*\(|(?m:^#insert)|@[A-Z_]+@")
        fn = functions(gsc)
        for name in ("run", "run_step", "boss_fight", "reward", "wait_interact", "wait_kill", "wait_shoot",
                     "wait_round", "wait_auto", "wait_collect", "wait_survive", "on_killed", "world"):
            self.assertIn(name, fn)
        rep = json.load(open(os.path.join(td, "bo3_ee_report.json"), encoding="utf-8"))
        wonder = [p for p in rep["parts"] if p.get("reward") == "wonder"]
        self.assertTrue(wonder and all(p["status"] == "partial" for p in wonder))
        for p in ("zone/zm_bw_ee.zone", "source_data/zm_bw_ee.gdt", "README.md"):
            self.assertTrue(os.path.isfile(os.path.join(td, p)), p)
        self.assertEqual(B.parse_gdt(open(os.path.join(td, "source_data", "zm_bw_ee.gdt"), encoding="utf-8").read()), {})

    def test_missing_needs_warned(self):
        ee = E.new_ee("zm_need")
        ee["steps"] = [dict(E.new_step(1), needs="ghost item")]
        rc, _td, _gsc = self.export(ee)
        self.assertEqual(rc, 0)
        self.assertTrue(any("ghost item" in w for w in X3.RESULT["warnings"]))

    def test_errors_block_export(self):
        ee = E.new_ee("zm_bad")
        ee["steps"] = [dict(E.new_step(1), trigger="dance")]
        rc, td, gsc = self.export(ee)
        self.assertEqual(rc, 1)
        self.assertEqual(gsc, "")

    def test_map_ee_steps_export_bo3(self):
        import map_buyables as MB
        import map_ee_steps as ES
        proj = MB.load_project(os.path.join(PROTO, "data", "maps", "imp_mustafar_m_lf_v2.json"))
        st = []
        ES.add_step(st, proj, None)
        ES.add_step(st, proj, None)
        td = tempfile.mkdtemp(prefix="bw_ee_bo3_mm_")
        rc = quiet(ES.export_bo3, proj, st, td, compile_check=False)
        self.assertEqual(rc, 0, X3.RESULT["checks"])
        gsc = open(os.path.join(td, "scripts", "zm", "zm_bw_ee.gsc"), encoding="utf-8").read()
        self.assertIn('"abs"', gsc)
        pts = re.findall(r'^    step\("[^"]+", .*?, \(([-\d.]+), ([-\d.]+), ([-\d.]+)\),', gsc, re.M)
        for (x, y, _z), s in zip(pts, st):
            self.assertAlmostEqual(float(x), float(s["pos"][0]), places=0)
            self.assertAlmostEqual(float(y), float(s["pos"][1]), places=0)


class Untouched(unittest.TestCase):
    def test_bo7_outputs_not_written(self):
        """the BO3 targets never write the BO7 mod files (generated GSC / store) or the gum data"""
        watch = [C.GSC, E.DATA_GSC, C.GUMS_JSON]
        before = {p: (_md5(p) if os.path.isfile(p) else None) for p in watch}
        td = tempfile.mkdtemp(prefix="bw_untouched_")
        quiet(G3.export, C.GUMS_JSON, os.path.join(td, "g"), compile_check=False, draw=False)
        quiet(X3.export_ee, E.load("zm_sat_firefly"), os.path.join(td, "e"), "t", compile_check=False)
        self.assertEqual(before, {p: (_md5(p) if os.path.isfile(p) else None) for p in watch})


if __name__ == "__main__":
    unittest.main()
