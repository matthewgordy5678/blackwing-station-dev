"""Tests for the Target: BO3 exports of the Enemy Maker, Bot Brain Maker, Mode Maker, Relic Maker and Battle Pass Maker
(tools/enemy_bo3_export.py, bot_bo3_export.py, mode_bo3_export.py, relic_bo3_export.py, battlepass_bo3_export.py,
bo3_ebm_common.py), 12-01.

    py -3.12 -m unittest tools/tests/test_bo3_enemy_bots_modes.py -v      (from blackwing_bo7_prototype)

Structure / parse checks, every output in a temp folder (BW_BO3_EXPORT_OUT points there). The BO3 linker is NOT run;
no BO3 install, usermap or mod is touched (the owner's BO3 project is only read for the holocron cross-check); the BO7
mod and data files are only read (their hashes are compared before / after). The acts gscc -g bo3 compile runs when
acts.exe exists.
"""
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROTO = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
import bo3_ebm_common as K  # noqa: E402
import enemy_bo3_export as EX  # noqa: E402
import bot_bo3_export as BX  # noqa: E402
import mode_bo3_export as MX  # noqa: E402
import relic_bo3_export as RX  # noqa: E402
import battlepass_bo3_export as PX  # noqa: E402

HAVE_ACTS = K.acts_exe() is not None
KEYWORDS = {"if", "while", "for", "switch", "return", "thread", "waittill", "notify", "endon", "wait", "case"}
DATA_FILES = [os.path.join(PROTO, "data", *p) for p in (("enemies", "enemies.json"), ("bots", "brain.json"),
                                                         ("modes", "modes.json"), ("modes", "rulesets.json"),
                                                         ("relics", "relics.json"), ("battlepass", "season.json"))]


def rd(p, enc="utf-8"):
    with open(p, encoding=enc) as fh:
        return fh.read()


def md5(p):
    if not os.path.isfile(p):
        return None
    with open(p, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


def quiet(fn, *a, **kw):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = fn(*a, log=lambda s: buf.write(s + "\n"), **kw)
    return rc, buf.getvalue()


def functions(gsc):
    out = {}
    for m in re.finditer(r"^function (?:autoexec )?(\w+)\(([^)]*)\)\s*\n\{", gsc, re.M):
        i, depth = m.end(), 1
        while depth and i < len(gsc):
            depth += {"{": 1, "}": -1}.get(gsc[i], 0)
            i += 1
        out[m.group(1)] = gsc[m.end():i - 1]
    return out


def called_functions(gsc):
    """local calls 'name(' / 'self name(' / '&name' that are not builtins: each must be defined in the file"""
    t = re.sub(r'"(?:[^"\\]|\\.)*"', '""', gsc)
    t = re.sub(r"//[^\n]*", "", t)
    names = set(re.findall(r"&(\w+)\b", t))
    names |= set(re.findall(r"(?:\bself|\]|\w) (\w+)\(", t))
    return names


class Base:
    """the checks every BO3 export must pass (mixed into one TestCase per tool)"""
    KIND = ""
    GSC = ""

    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.mkdtemp(prefix="bw_bo3_ebm_")
        os.environ["BW_BO3_EXPORT_OUT"] = cls.td
        cls.hashes = {p: md5(p) for p in DATA_FILES}
        cls.out = os.path.join(cls.td, cls.KIND)
        cls.rc, cls.log = cls.run_export(cls.out)
        cls.gsc = rd(os.path.join(cls.out, "scripts", "zm", cls.GSC + ".gsc"))
        cls.rep = json.loads(rd(os.path.join(cls.out, "bo3_%s_report.json" % cls.KIND)))
        cls.readme = rd(os.path.join(cls.out, "README.md"))

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("BW_BO3_EXPORT_OUT", None)
        shutil.rmtree(cls.td, ignore_errors=True)

    def test_export_ok(self):
        self.assertEqual(self.rc, 0, self.log[-3000:])
        self.assertTrue(self.rep["result"]["ok"])
        self.assertTrue(all(c["ok"] for c in self.rep["result"]["checks"]), self.rep["result"]["checks"])

    def test_files(self):
        for p in ("scripts/zm/%s.gsc" % self.GSC, "zone/%s.zone" % self.GSC, "README.md", "bo3_%s_report.json" % self.KIND):
            self.assertTrue(os.path.isfile(os.path.join(self.out, p)), p)
        self.assertFalse(os.path.isdir(os.path.join(self.out, "_compile")), "compile work folder left behind")

    def test_zone_line(self):
        z = rd(os.path.join(self.out, "zone", self.GSC + ".zone"))
        self.assertIn("scriptparsetree,scripts/zm/%s.gsc" % self.GSC, z)

    def test_t7_rules(self):
        self.assertTrue(K.braces_ok(self.gsc))
        self.assertNotRegex(self.gsc, r"^\s*foreach\s*\(")
        self.assertNotRegex(self.gsc, r"=\s*\[\]")
        self.assertNotRegex(self.gsc, r"(?m)^#insert")
        self.assertIn("#namespace %s;" % self.GSC, self.gsc)
        self.assertIn('system::register("%s"' % self.GSC, self.gsc)
        self.assertNotIn("@", re.sub(r'"(?:[^"\\]|\\.)*"', '""', self.gsc.split("#namespace")[1]), "template token left")

    def test_local_calls_defined(self):
        fns = set(functions(self.gsc))
        builtin_like = {n for n in called_functions(self.gsc) if n[:1].isupper()}
        local = called_functions(self.gsc) - builtin_like
        missing = sorted(n for n in local if n not in fns and n not in KEYWORDS)
        self.assertFalse(missing, missing)

    def test_readme_lists_unmappable(self):
        self.assertIn("## Cannot be ported", self.readme)
        self.assertIn("## How each feature maps to BO3", self.readme)
        for m in self.rep["mapping"]:
            self.assertIn(m["status"], ("full", "partial", "none"))

    def test_bo7_data_unchanged(self):
        for p, h in self.hashes.items():
            self.assertEqual(md5(p), h, p)

    def test_output_only_in_temp(self):
        self.assertTrue(os.path.abspath(self.out).startswith(os.path.abspath(self.td)))

    @unittest.skipUnless(HAVE_ACTS, "acts.exe not found")
    def test_acts_compiled(self):
        self.assertTrue(any("acts gscc -g bo3 compiles" in c["check"] and c["ok"] for c in self.rep["result"]["checks"]))


class Enemies(Base, unittest.TestCase):
    KIND, GSC = "enemies", "zm_bw_enemies"

    @classmethod
    def run_export(cls, out):
        return quiet(EX.export, None, out, compile_check=HAVE_ACTS)

    def test_rows_match_data(self):
        d = json.loads(rd(DATA_FILES[0]))
        ids = re.findall(r'^    e = en\("([^"]+)", "[^"]*", "([a-z]+)", "([a-z_]+)"\);', self.gsc, re.M)
        self.assertEqual([i[0] for i in ids], [e["id"] for e in d["enemies"]])
        self.assertEqual([i[1] for i in ids], [e["kind"] for e in d["enemies"]])
        hounds = [e["id"] for e in d["enemies"] if e.get("subclass") == "zombie_hellhound"]
        for i, _k, g in ids:
            self.assertEqual(g == "zombie_dog", i in hounds)

    def test_runtime_pieces(self):
        f = functions(self.gsc)
        for n in ("promote", "health_for", "speed_for", "boss_round", "specials_think", "spawn_think", "actor_damage",
                  "player_damage", "zombie_died", "fire_pool", "shoot", "heal_others", "teleport", "explode"):
            self.assertIn(n, f)
        self.assertIn("level.zombie_total = 1", f["boss_round"])

    def test_every_ability_mapped(self):
        import enemy_build as EB
        self.assertTrue(set(EB.ABILITY_NAMES) <= set(EX.ABILITY_MAP))
        self.assertEqual(set(EX.ABILITY_CODES), set(EB.ABILITIES))
        for name, code in EX.ABILITY_CODES.items():
            self.assertEqual(code, EB.ABILITIES[name][0])

    def test_unmappable_listed(self):
        u = self.rep["result"]["unmappable"]
        self.assertTrue(any("AI types" in x for x in u))
        self.assertTrue(any("body" in x for x in u))


class Bots(Base, unittest.TestCase):
    KIND, GSC = "bots", "zm_bw_botbrain"

    @classmethod
    def run_export(cls, out):
        return quiet(BX.export, out, 3, "computers", compile_check=HAVE_ACTS)

    def test_test_clients_and_companion(self):
        f = functions(self.gsc)
        self.assertIn("AddTestClient()", f["add_computer"])
        self.assertIn("BotSetGoal(", f["go_to"])
        self.assertIn("auto_revive", f["revive_step"])
        self.assertIn('Spawn("script_model"', f["companion_start"])
        self.assertIn("zm_perks::give_perk(", f["buy_step"])
        self.assertIn('notify("trigger", self)', f["door_step"])

    def test_profiles(self):
        import bot_brain_core as BC
        d = BC.load()
        names = re.findall(r'^    p = prof\("([^"]+)"', self.gsc, re.M)
        self.assertEqual(names, [p["name"] for p in d["profiles"]])
        for k in BC.FIELD_KEYS:
            self.assertIn(k, BX.FIELD_MAP)
        self.assertIn("bw_bb_count", self.gsc)
        self.assertIn('GetDvarInt("bw_bb_count", 3)', self.gsc)

    def test_bot_players_documented(self):
        feats = [m["feature"] for m in self.rep["mapping"]]
        self.assertIn("bot players", feats)
        self.assertIn("test clients", self.readme)
        self.assertIn("companion", self.readme)

    def test_data_argument(self):
        import bot_brain_core as BC
        d = BC.load()
        d["profiles"] = d["profiles"][:2]
        first = d["profiles"][0]["name"]
        d["assign"].update({"mode": "all", "all": first, "role": [first] * 4, "era": {}, "slots": {}})
        out = os.path.join(self.td, "bots_data")
        rc, log = quiet(BX.export, out, 1, "companion", compile_check=False, data=d)
        self.assertEqual(rc, 0, log[-2000:])
        g = rd(os.path.join(out, "scripts", "zm", "zm_bw_botbrain.gsc"))
        self.assertEqual(len(re.findall(r"^    p = prof\(", g, re.M)), 2)
        self.assertIn('kind = "companion";', g)


class Modes(Base, unittest.TestCase):
    KIND, GSC = "modes", "zm_bw_modes"

    @classmethod
    def run_export(cls, out):
        return quiet(MX.export, None, None, out, 4, compile_check=HAVE_ACTS)

    def test_rows(self):
        import mode_build as MB
        import mode_blocks as MBL
        data = MB.load_data()
        rs = MBL.load_rulesets()["rulesets"]
        out = {r["id"] for r in rs if MBL.ext_on(r)}  # Extinction has no Black Ops III script yet: the export leaves it out and says so
        rs = [r for r in rs if r["id"] not in out]
        self.assertEqual(re.findall(r'^    mode\("([^"]+)"', self.gsc, re.M), [m["id"] for m in data["modes"] if m["id"] not in out])
        self.assertEqual(re.findall(r'^    r = rs\("([^"]+)"', self.gsc, re.M), [r["id"] for r in rs])
        for c in data["rules_catalogue"]:
            self.assertIn(c["dvar"], MX.RULE_MAP)
        self.assertTrue(set(MBL.STATS) <= set(MX.STAT_MAP))

    def test_owner_dvars(self):
        f = functions(self.gsc)
        for k, (_st, _how, own) in MX.RULE_MAP.items():
            if own:
                self.assertIn('case "%s": return "%s";' % (k, own), f["owner_dvar"])

    def test_ruleset_runtime(self):
        f = functions(self.gsc)
        for n in ("cash", "cash_add", "buy", "offer_pick3", "wave", "meta_load", "meta_save", "input_think", "hud_think"):
            self.assertIn(n, f)
        self.assertIn("zm_magicbox::hide_chest", f["wave"])


class Relics(Base, unittest.TestCase):
    KIND, GSC = "relics", "zm_bw_relics"

    @classmethod
    def run_export(cls, out):
        return quiet(RX.export, None, out, compile_check=HAVE_ACTS)

    def test_holocrons_not_generated(self):
        d = json.loads(rd(DATA_FILES[4], "utf-8-sig"))
        import relic_maker_core as RC                           # 12-03: the relics of BO7's own maps stay in BO7
        gen = [r["id"] for r in d["relics"] if r.get("owner") in ("relic_maker", "modes") and r.get("enabled", True)
               and not RC.EFFECTS.get((r.get("effect") or {}).get("type"), {}).get("bo7_only")]
        holo = [r["id"] for r in d["relics"] if r.get("owner") == "holocrons" and r.get("enabled", True)]
        rows = re.findall(r'^    rl\("([^"]+)"', self.gsc, re.M)
        self.assertEqual(sorted(rows), sorted(gen))
        self.assertFalse(set(rows) & set(holo))
        txt = rd(os.path.join(self.out, "holocrons_in_your_bo3_map.txt"))
        for h in holo:
            self.assertIn("outbreak_relic_" + h, txt)

    def test_every_effect_mapped(self):
        import relic_maker_core as RC
        self.assertTrue({t for t, e in RC.EFFECTS.items() if not e.get("bo7_only")} <= set(RX.EFFECT_MAP))
        for t, (st, _h) in RX.EFFECT_MAP.items():
            if st != "none":
                self.assertIn('"%s"' % t, self.gsc, t)

    def test_owner_ids_reader(self):
        td = tempfile.mkdtemp(prefix="bw_fake_bo3_")
        try:
            os.makedirs(os.path.join(td, "scripts", "zm"))
            with open(os.path.join(td, "scripts", "zm", "outbreak_cursed.gsc"), "w") as fh:
                fh.write('function relics()\n{\n    return array(\n        array("a1", "A", 1, 1, 1),\n'
                         '        array("b_2", "B", 2, 1, 1));\n}\n')
            self.assertEqual(RX.owner_holocron_ids(td), ["a1", "b_2"])
            self.assertIsNone(RX.owner_holocron_ids(os.path.join(td, "nope")))
        finally:
            shutil.rmtree(td, ignore_errors=True)


class BattlePass(Base, unittest.TestCase):
    KIND, GSC = "battlepass", "zm_bw_battlepass"

    @classmethod
    def run_export(cls, out):
        return quiet(PX.export, None, out, compile_check=HAVE_ACTS)

    def test_tiers(self):
        S = json.loads(rd(DATA_FILES[5]))
        rows = re.findall(r'^    tier\((\d+), (\d+), "([a-z]+)", (\d+), "([^"]*)"', self.gsc, re.M)
        self.assertEqual(len(rows), len(S["tiers"]))
        for (n, xp, kind, amount, val), t in zip(rows, S["tiers"]):
            self.assertEqual((int(n), int(xp), kind), (t["tier"], t["xp"], t["type"]))
            if kind == "perk":
                self.assertEqual(val, PX.PERK_MAP[t["reward_id"]])
        self.assertIn("specialty_armorvest", self.gsc)          # BO7 Juggernog -> BO3 specialty_armorvest

    def test_hooks(self):
        f = functions(self.gsc)
        for n in ("add_xp", "set_xp", "load_record", "save_record", "rewards_think", "show"):
            self.assertIn(n, f)
        self.assertIn("IsTestClient", f["on_player_spawned"])


class Common(unittest.TestCase):
    def test_prepare_refuses_outside(self):
        with self.assertRaises(RuntimeError):
            K.prepare(os.path.join(PROTO, "data"))

    def test_windows_have_target(self):
        for f, script in (("enemy_maker.pyw", "enemy_bo3_export.py"), ("bot_brain_maker.pyw", "bot_bo3_export.py"),
                          ("mode_maker.pyw", "mode_bo3_export.py"), ("relic_maker.pyw", "relic_bo3_export.py"),
                          ("battlepass_maker.pyw", "battlepass_bo3_export.py")):
            t = rd(os.path.join(TOOLS, f))
            self.assertIn("K3.target_combo(", t, f)
            self.assertIn('"%s"' % script, t, f)
            # 12-01 claude-cod-coverage: enemy_maker routes every non-BO7 Target (BO3 + WaW / BO1 via game_targets)
            self.assertTrue('== "BO3"' in t or ('!= "BO7"' in t and "GT.is_other(" in t), f)

    def test_done_text(self):
        ok, msg = K.done_text("enemies", 0, {"ok": True, "out": "X", "unmappable": ["a", "b"]})
        self.assertTrue(ok)
        self.assertIn("2 feature(s)", msg)
        ok, _m = K.done_text("enemies", 1, None)
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
