"""Tests for the Target BO3 output of the Character, Voice and Text makers (12-01, claude-bo3-char-voice-text).

    py -3.12 -m unittest tools/tests/test_bo3_char_voice_text.py -v      (from blackwing_bo7_prototype)

Structure checks on a small FAKE owner BO3 project in a temp folder (his real project, usermaps and Kronos are never
written; nothing is read from them either, except the acts.exe path). Output goes to a temp BW_BO3_EXPORT_OUT.
The generated GSC is compiled with acts gscc -g bo3 when acts.exe exists (offline; no BO3 linker).
"""
import contextlib
import csv
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import unittest
import wave

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import bo3_target as T  # noqa: E402
import character_bo3_export as CX  # noqa: E402
import voice_bo3_export as VX  # noqa: E402
import text_bo3_export as TX  # noqa: E402
from bo3_gums_ee import common as B  # noqa: E402

HAVE_ACTS = B.acts_exe() is not None

SLOT_GDT = """{
	"c_zom_der_dempsey_mpc_fb" ( "xmodel.gdf" )
	{
		"filename" "zm_outbreak\\\\zm_outbreak_jedi_luke.xmodel_bin"
		"type" "animated"
	}
	"c_zom_der_dempsey_viewhands" ( "xmodel.gdf" )
	{
		"filename" "kingslayer_characters\\\\t8\\\\c_t8_zmb_mob_hero_viewhands.xmodel_bin"
		"type" "animated"
	}
	"i_some_image" ( "image.gdf" )
	{
		"filename" "x.png"
	}
}
"""
HEROES_GDT = """{
	"zm_outbreak_hero_han" ( "xmodel.gdf" )
	{
		"filename" "zm_outbreak\\\\zm_outbreak_hero_han.xmodel_bin"
	}
}
"""


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


def tone(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(b"".join(struct.pack("<h", (i % 50) * 300) for i in range(4800)))


def jload(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def read(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="bw_bo3_cvt_")
        cls._env = os.environ.get("BW_BO3_EXPORT_OUT")
        cls.out = os.path.join(cls.tmp, "out")
        os.environ["BW_BO3_EXPORT_OUT"] = cls.out
        p = cls.bo3 = os.path.join(cls.tmp, "bo3")
        os.makedirs(os.path.join(p, "sheets"))
        os.makedirs(os.path.join(p, "source_data"))
        os.makedirs(os.path.join(p, "zone_source"))
        with open(os.path.join(p, "sheets", "player_characters.json"), "w", encoding="utf-8") as fh:
            json.dump([{"id": "settings", "kind": "settings"},
                       {"id": "dempsey", "kind": "slot", "index": 0, "stock": "c_zom_der_dempsey", "body": "zm_outbreak_jedi_luke",
                        "shown_name": "Luke Skywalker"},
                       {"id": "model_luke", "kind": "model", "role": "hero", "shown_name": "Luke Skywalker", "built": True,
                        "body": "zm_outbreak_jedi_luke", "face": "luke", "attach": True, "order": 1},
                       {"id": "model_han", "kind": "model", "role": "hero", "shown_name": "Han Solo", "built": True,
                        "body": "zm_outbreak_hero_han", "face": "han", "attach": True, "order": 2,
                        "outfits": [{"id": "hoth", "name": "Hoth", "model": "zm_outbreak_hero_han_hoth"}]}], fh)
        with open(os.path.join(p, "sheets", "signature_perks.json"), "w", encoding="utf-8") as fh:
            json.dump({"characters": [], "default_perks": {}}, fh)
        with open(os.path.join(p, "source_data", "zm_outbreak_characters.gdt"), "w", encoding="utf-8") as fh:
            fh.write(SLOT_GDT)
        with open(os.path.join(p, "source_data", "zm_outbreak_heroes.gdt"), "w", encoding="utf-8") as fh:
            fh.write(HEROES_GDT)
        with open(os.path.join(p, "zone_source", "zm_test.zone"), "w", encoding="utf-8") as fh:
            fh.write("xmodel,zm_outbreak_jedi_luke\n")
        # alias header of the owner (the voice export reads it via sound_bo3_export.owner_header -> T.bo3_project)
        cls._proj = os.environ.get("BW_BO3_PROJECT")
        cls.heroes = [
            {"idx": 0, "row": {"idx": 0, "name": "RANDOM"}, "bo3_id": None},
            {"idx": 1, "row": {"idx": 1, "name": "LUKE SKYWALKER"}, "bo3_id": "model_luke",
             "sig": ["light", "Skywalker's Hope", "dmg", 1.15, "x"], "body": "body_c_sat_usa_pl_jack_base"},
            {"idx": 2, "row": {"idx": 2, "name": "HAN SOLO (HOTH)"}, "bo3_id": "model_han", "bo3_slot": 0,
             "sig": ["neutral", "Scoundrel", "pts_kill", 10, "y"], "outfits": [["a"]]},
            {"idx": 3, "row": {"idx": 3, "name": "OUTRIDER"}, "bo3_id": None, "body": "body_c_sat_usa_pl_jill_base"},
            {"idx": 4, "row": {"idx": 4, "name": "SOME BO7 GUY"}, "bo3_id": None, "body": "body_c_sat_secret_bo7"},
        ]
        cls.cr = quiet(CX.export, heroes=cls.heroes, bo3=p)
        # voices: two heroes, one wav in his sound_assets, one outside, one missing
        tone(os.path.join(p, "sound_assets", "zm_outbreak", "vox_luke_a.wav"))
        tone(os.path.join(cls.tmp, "elsewhere", "vox_han_b.wav"))
        lines = {"heroes": {
            "luke": {"speakers": ["luke"], "lines": [
                {"event": "round_start", "text": "Luke: go", "wav": os.path.join(p, "sound_assets", "zm_outbreak", "vox_luke_a.wav"), "id": "v1"},
                {"event": "round_start", "text": "Luke: again", "wav": os.path.join(p, "sound_assets", "zm_outbreak", "vox_luke_a.wav"), "id": "v2"},
                {"event": "multi_kill", "text": "Luke: wow", "wav": os.path.join(cls.tmp, "nope.wav"), "id": "v3"}]},
            "han": {"speakers": ["han"], "lines": [
                {"event": "player_down", "text": "Han: ow", "wav": os.path.join(cls.tmp, "elsewhere", "vox_han_b.wav"), "id": "h1"}]},
            "nobody": {"speakers": [], "lines": [
                {"event": "kill", "text": "x", "wav": os.path.join(p, "sound_assets", "zm_outbreak", "vox_luke_a.wav"), "id": "n1"}]}}}
        cls.lines_json = os.path.join(cls.tmp, "lines.json")
        with open(cls.lines_json, "w", encoding="utf-8") as fh:
            json.dump(lines, fh)
        plan = os.path.join(cls.tmp, "plan.json")
        with open(plan, "w", encoding="utf-8") as fh:
            json.dump({"ops": {"carv": {"hero": "luke", "slots": {"aa": "v2"}}}}, fh)
        cls.vr = quiet(VX.export, lines_json=cls.lines_json, plan_json=plan, bo3=p)
        # text
        sj = os.path.join(cls.tmp, "strings.json")
        with open(sj, "w", encoding="utf-8") as fh:
            json.dump({"translations": {"de": {"perk.jugg.name": "Juggernog DE"}, "xx": {}},
                       "strings": [
                           {"id": "perk.jugg.name", "text": "Juggernog", "area": "perk", "where": [["src", "a", 1]]},
                           {"id": "perk.jugg.desc", "text": "Costs %d points, 20% damage \"up\"\nline two", "area": "perk",
                            "where": [["hand", "b", 2]]},
                           {"id": "test.thing", "text": "debug words", "area": "test", "where": [["hand", "c", 3]]},
                           {"id": "hero." + "x" * 90, "text": "long id", "area": "hero", "where": [["unclear", "d", 4]]}]}, fh)
        cls.tr = quiet(TX.export, strings_json=sj)

    @classmethod
    def tearDownClass(cls):
        if cls._env is None:
            os.environ.pop("BW_BO3_EXPORT_OUT", None)
        else:
            os.environ["BW_BO3_EXPORT_OUT"] = cls._env
        shutil.rmtree(cls.tmp, ignore_errors=True)


class TestCharacters(Base):
    def test_out_layout(self):
        d = self.cr["out"]
        self.assertEqual(os.path.abspath(d), os.path.abspath(os.path.join(self.out, "characters")))
        for f in ("sheets/player_characters_blackwing.json", "sheets/signature_perks_blackwing.json",
                  "source_data/blackwing_characters.gdt", "zone/blackwing_characters.zone",
                  "scripts/zm/zm_blackwing_characters_bo3.gsc", "roster_bo3.json", "cant_map.txt", "README.txt"):
            self.assertTrue(os.path.isfile(os.path.join(d, f)), f)

    def test_rows_owner_format(self):
        rows = jload(os.path.join(self.cr["out"], "sheets", "player_characters_blackwing.json"))
        by = {r["bw_idx"]: r for r in rows}
        self.assertNotIn(0, by)                                   # RANDOM is not a character
        self.assertEqual(by[1]["id"], "model_luke")
        self.assertEqual(by[1]["body"], "zm_outbreak_jedi_luke")
        self.assertEqual(by[2]["outfits"][0]["model"], "zm_outbreak_hero_han_hoth")
        self.assertEqual(by[3]["body"], "c_t7_mp_hunter_mpc_fb1_skin1")   # stock specialist
        self.assertEqual(by[3]["bw_source"], "stock")
        self.assertNotIn(4, by)
        for r in rows:
            for k in ("id", "kind", "role", "shown_name", "body", "attach"):
                self.assertIn(k, r)

    def test_no_bo7_names_anywhere(self):
        for root, _d, files in os.walk(self.cr["out"]):
            for f in files:
                if f in ("cant_map.txt", "roster_bo3.json"):   # reports: they name what could not map
                    continue
                t = read(os.path.join(root, f))
                self.assertNotIn("body_c_sat", t, f)
                self.assertNotIn("sat_usa_pl", t, f)

    def test_cant_map(self):
        t = read(os.path.join(self.cr["out"], "cant_map.txt"))
        self.assertIn("SOME BO7 GUY", t)
        self.assertIn("OUTRIDER", t)                              # stock, but not in the Mod Tools' model_export

    def test_sig_rows(self):
        s = jload(os.path.join(self.cr["out"], "sheets", "signature_perks_blackwing.json"))
        names = {c["name"]: c for c in s["characters"]}
        self.assertEqual(names["Luke Skywalker"], {"name": "Luke Skywalker", "side": "light", "perk": "Skywalker's Hope",
                                                   "kind": "dmg", "value": 1.15})
        self.assertIn("Han Solo", names)

    def test_slot_gdt(self):
        t = read(os.path.join(self.cr["out"], "source_data", "blackwing_characters.gdt"))
        self.assertTrue(B.braces_ok(t))
        self.assertIn('"c_zom_der_dempsey_mpc_fb" ( "xmodel.gdf" )', t)
        self.assertIn('"c_zom_der_dempsey_viewhands" ( "xmodel.gdf" )', t)
        self.assertIn("zm_outbreak\\\\zm_outbreak_hero_han.xmodel_bin", t)   # Han took slot 0
        self.assertNotIn("i_some_image", t)

    def test_zone(self):
        z = read(os.path.join(self.cr["out"], "zone", "blackwing_characters.zone")).splitlines()
        self.assertIn("xmodel,zm_outbreak_hero_han", z)
        self.assertTrue(any(l.startswith("xmodel,zm_outbreak_jedi_luke") and "already" in l for l in z))

    @unittest.skipUnless(HAVE_ACTS, "acts.exe")
    def test_gsc_compiles_bo3(self):
        ok, det = B.acts_compile(os.path.join(self.cr["out"], "scripts", "zm", "zm_blackwing_characters_bo3.gsc"),
                                 os.path.join(self.tmp, "acts_c"))
        self.assertTrue(ok, det)


class TestVoice(Base):
    def test_csv(self):
        p = os.path.join(self.vr["out"], "sound", "aliases", "blackwing_vo.csv")
        rows = list(csv.reader(io.StringIO(read(p))))
        head = rows[0]
        self.assertEqual(head[:4], ["Name", "Behavior", "Storage", "FileSpec"])
        body = {r[0]: dict(zip(head, r)) for r in rows[1:]}
        a = body["zmb_outbreak_vox_plr_luke_round_start_01"]
        self.assertEqual(a["FileSpec"], "zm_outbreak\\vox_luke_a.wav")       # his file, in place
        self.assertEqual(a["Template"], "UIN_MOD")
        self.assertEqual(a["VolMin"], "85")
        self.assertEqual(body["zmb_outbreak_vox_plr_han_player_down_01"]["FileSpec"], "blackwing_vo\\vox_han_b.wav")
        self.assertEqual(len(rows) - 1, self.vr["aliases"])

    def test_copied_only_outside(self):
        self.assertTrue(os.path.isfile(os.path.join(self.vr["out"], "sound_assets", "blackwing_vo", "vox_han_b.wav")))
        self.assertFalse(os.path.isdir(os.path.join(self.vr["out"], "sound_assets", "zm_outbreak")))
        self.assertEqual(self.vr["copied"], 1)

    def test_hooks_and_plan_order(self):
        h = jload(os.path.join(self.vr["out"], "hooks.json"))
        self.assertIn("plr_luke_round_start", h["hooks"])
        self.assertIn("plr_han_player_down", h["hooks"])
        sheet = jload(os.path.join(self.vr["out"], "sheets", "voices_blackwing.json"))
        luke = [r for r in sheet if r["speaker"] == "luke"]
        self.assertEqual(luke[0]["from"], "v2")                  # the Voice Maker's planned line first
        self.assertTrue(luke[0]["planned"])
        for r in sheet:
            for k in ("id", "kind", "event", "speaker", "alias", "text"):
                self.assertIn(k, r)
        self.assertEqual(h["body_to_char"].get("zm_outbreak_jedi_luke"), "luke")

    def test_cant_map(self):
        t = read(os.path.join(self.vr["out"], "cant_map.txt"))
        self.assertIn("wav missing", t)
        self.assertIn("nobody", t)

    def test_szc(self):
        s = jload(os.path.join(self.vr["out"], "sound", "zoneconfig", "blackwing_vo_szc_sources.json"))
        self.assertEqual(s[0]["Type"], "ALIAS")
        self.assertEqual(s[0]["Filename"], "blackwing_vo.csv")

    @unittest.skipUnless(HAVE_ACTS, "acts.exe")
    def test_gsc_compiles_bo3(self):
        ok, det = B.acts_compile(os.path.join(self.vr["out"], "scripts", "zm", "zm_blackwing_vo_bo3.gsc"),
                                 os.path.join(self.tmp, "acts_v"))
        self.assertTrue(ok, det)


class TestText(Base):
    def str_text(self):
        with open(os.path.join(self.tr["out"], "share", "raw", "localizedstrings", "blackwing.str"), encoding="utf-8", newline="") as fh:
            return fh.read()

    def test_str_format(self):
        t = self.str_text()
        self.assertTrue(t.startswith('VERSION\t\t\t"1"\r\n'))
        self.assertTrue(t.rstrip().endswith("ENDMARKER"))
        self.assertIn('REFERENCE\t\t\tPERK_JUGG_NAME\r\nLANG_ENGLISH\t\t\t"Juggernog"\r\nLANG_GERMAN\t\t\t"Juggernog DE"', t)
        self.assertNotIn("debug words", t)                        # area test left out

    def test_values_and_escapes(self):
        t = self.str_text()
        self.assertIn('"Costs &&1 points, 20% damage \\"up\\"\\nline two"', t)

    def test_refs(self):
        r = jload(os.path.join(self.tr["out"], "string_refs.json"))
        self.assertEqual(r["perk.jugg.name"]["ref"], "&BLACKWING_PERK_JUGG_NAME")
        self.assertEqual(r["perk.jugg.desc"]["values"], 1)
        long_ref = r["hero." + "x" * 90]["reference"]
        self.assertLessEqual(len(long_ref), TX.REF_MAX)
        for v in r.values():
            self.assertRegex(v["reference"], r"^[A-Z][A-Z0-9_]*$")

    def test_zone_and_notes(self):
        self.assertEqual(read(os.path.join(self.tr["out"], "zone", "blackwing_text.zone")).strip(), "localize,blackwing")
        c = read(os.path.join(self.tr["out"], "cant_map.txt"))
        self.assertIn("'xx'", c)                                  # unknown language code
        self.assertIn("unknown generator", c)


class TestTargetSwitch(unittest.TestCase):
    """the windows carry a Target: BO7 / BO3 switch; BO7 stays the default"""
    def test_windows(self):
        for f, mod in (("character_maker.pyw", "character_bo3_export"), ("voice_maker.pyw", "voice_bo3_export"),
                       ("text_maker.pyw", "text_bo3_export")):
            t = read(os.path.join(TOOLS, f))
            # 12-01 claude-cod-coverage: choices + BO7 default via game_targets (see test_cod_coverage.py)
            self.assertTrue('values=("BO7", "BO3")' in t or "GT.labels_for(" in t, f)
            self.assertTrue('StringVar(value="BO7")' in t or "GT.initial_target(" in t, f)
            self.assertIn("import " + mod, t, f)

    def test_cli(self):
        for f in ("character_maker_core.py", "voice_maker_core.py", "text_maker_core.py", "bo3_vo_pack.py"):
            self.assertIn('"--target"', read(os.path.join(TOOLS, f)), f)

    def test_out_root_guard(self):
        old = os.environ.get("BW_BO3_EXPORT_OUT")
        try:
            os.environ["BW_BO3_EXPORT_OUT"] = tempfile.gettempdir()
            with self.assertRaises(RuntimeError):
                T.out_dir("..")
        finally:
            if old is None:
                os.environ.pop("BW_BO3_EXPORT_OUT", None)
            else:
                os.environ["BW_BO3_EXPORT_OUT"] = old


if __name__ == "__main__":
    unittest.main()
