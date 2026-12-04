"""Tests for the Target BO3 output of the HUD, Sound and Weapon makers (12-01, claude-bo3-hud-snd-wpn).

    py -3.12 -m unittest tools/tests/test_bo3_hud_snd_wpn.py -v      (from blackwing_bo7_prototype)

Structure checks only: the BO3 linker is NOT run, the owner's BO3 project / usermaps are NOT written (read only: his
alias header, weapon table, GDT names) and Kronos is not touched. Everything is written to a temp folder
(BW_BO3_EXPORT_OUT) and data\\bo3_export\\weapon_map.json is redirected to a temp file.
"""
import csv
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import unittest
import wave

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import bo3_target as T  # noqa: E402
import hud_bo3_export as H  # noqa: E402
import sound_bo3_export as S  # noqa: E402
import sound_budget  # noqa: E402
import weapon_bo3_export as W  # noqa: E402

try:
    from lupa import LuaRuntime
except ImportError:  # the HUD Maker's checks need lupa too
    LuaRuntime = None

VALS = {  # hud_maker --cli status, 12-01
    "b3": {"S": 1.5, "right_margin": 40, "top_y": 60, "line_height": 26, "label_width": 110, "digits": 5, "digit_width": 16,
           "label_gap": 8, "lsize": 22, "nsize": 26, "rgb": [1.0, 1.0, 1.0]},
    "b3_shadow": {"v": True}, "hitdmg": {"v": 45}, "perkrow": {"step": 51, "size": 48, "cols": 34}, "perkrow_y": {"v": 948},
    "tm_box": {"w": 300, "h": 30}, "tm_font": {"v": 20}, "tm_plate": {"v": [0.55, 0.04, 0.04]}, "tm_text": {"v": [1, 1, 1]},
    "tm_y": {"y": 6, "y2": 6}, "zcount_on": {"v": True}, "zcount_x": {"v": 0}, "zcount_y": {"v": 0},
}

LUA_MOCK = r"""
local made = {}
local function el()
  local e = { kids = {}, text = nil, alpha = 1 }
  function e:setLeftRight(a, b, c, d) self.lr = { a, b, c, d } end
  function e:setTopBottom(a, b, c, d) self.tb = { a, b, c, d } end
  function e:setImage(i) self.image = i end
  function e:setRGB(r, g, b) self.rgb = { r, g, b } end
  function e:setAlpha(a) self.alpha = a end
  function e:setTTF(f) self.ttf = f end
  function e:setAlignment(a) self.align = a end
  function e:setText(t) self.text = t end
  function e:setPriority(p) end
  function e:addElement(k) table.insert(self.kids, k) end
  function e:subscribeToModel(m, fn) fn(m) end
  table.insert(made, e)
  return e
end
CoD = {}
Enum = { LUIAlignment = { LUI_ALIGNMENT_LEFT = 0, LUI_ALIGNMENT_RIGHT = 1, LUI_ALIGNMENT_CENTER = 2 },
         UIVisibilityBit = { BIT_HUD_VISIBLE = 1, BIT_GAME_ENDED = 2, BIT_SCOREBOARD_OPEN = 3, BIT_UI_ACTIVE = 4 } }
LUI = { UIElement = { new = el }, UIImage = { new = el }, UIText = { new = el } }
Engine = { GetModelForController = function() return {} end, CreateModel = function(p, n) return n end,
           GetModel = function(p, n) return n end,
           GetModelValue = function(m) if m == "bw_zcount" then return 24 elseif m == "bw_hits_taken" then return 2 else return 3 end end,
           IsVisibilityBitSet = function(c, b) return b == 1 end, DvarInt = function() return 0 end }
RegisterImage = function(n) return n end
MOCK_MADE = made
"""


def read(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


class TmpOut(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bw_bo3_test_")
        self._env = os.environ.get("BW_BO3_EXPORT_OUT")
        os.environ["BW_BO3_EXPORT_OUT"] = os.path.join(self.tmp, "out")

    def tearDown(self):
        if self._env is None:
            os.environ.pop("BW_BO3_EXPORT_OUT", None)
        else:
            os.environ["BW_BO3_EXPORT_OUT"] = self._env
        shutil.rmtree(self.tmp, ignore_errors=True)


# ============================================================================================ HUD
class HudBo3(TmpOut):
    def test_layout_is_bo7_values_times_two_thirds(self):
        L = H.layout(VALS, perks=12)
        z = L["counter"]["rows"][0]
        self.assertEqual(z["name"], "ZOMBIES")
        self.assertAlmostEqual(z["number"][2], (1920 - 40 * 1.5) * 2 / 3, places=1)   # right edge 1240
        self.assertAlmostEqual(L["perks"]["y"], 948 * 2 / 3, places=1)
        self.assertEqual(L["tag"]["box"], [540.0, 4.0, 740.0, 24.0])
        self.assertLessEqual(L["perks"]["cols"] * L["perks"]["step"], 1280, "perk row wider than the BO3 screen")

    def test_export_files_and_lua_structure(self):
        r = H.export(dict(VALS), perks=12, say=lambda s: None)
        d = r["out"]
        self.assertEqual(r["lua_problems"], [])
        lua = read(r["lua"])
        self.assertIn("CoD.BlackwingHudBo3.new = function ( menu, controller )", lua)
        self.assertEqual(H.check_lua(lua), [])
        self.assertTrue(H.check_lua("foo = 1\n"), "a bare global must be flagged")
        self.assertTrue(H.check_lua("function bar()\nend\n"), "a global function must be flagged")
        for rel in ("scripts/zm/zm_blackwing_hud_bo3.gsc", "scripts/zm/zm_blackwing_hud_bo3.csc", "source_data/blackwing_hud.gdt",
                    "zone_lines.txt", "README.txt", "layout.json", "texture_assets/blackwing_hud/bw_hud_plate_c.png"):
            self.assertTrue(os.path.isfile(os.path.join(d, rel)), rel)
        # zone lines name the files that exist
        zone = read(os.path.join(d, "zone_lines.txt")).splitlines()
        for ln in zone:
            if ln.startswith(("rawfile,", "scriptparsetree,")):
                self.assertTrue(os.path.isfile(os.path.join(d, ln.split(",", 1)[1])), ln)
        self.assertIn("material,bw_hud_plate", zone)
        self.assertIn("image,i_bw_hud_plate", zone)
        # GSC and CSC register the same clientuimodel fields; braces balanced
        g = read(os.path.join(d, "scripts/zm/zm_blackwing_hud_bo3.gsc"))
        c = read(os.path.join(d, "scripts/zm/zm_blackwing_hud_bo3.csc"))
        fields = lambda t: re.findall(r'clientfield::register\( "clientuimodel", "(\w+)", VERSION_SHIP, (\d+)', t)
        self.assertEqual(fields(g), fields(c))
        self.assertEqual(len(fields(g)), 3)
        for t in (g, c):
            self.assertEqual(t.count("{"), t.count("}"))
            self.assertEqual(t.count("("), t.count(")"))
        # PNG header + size
        with open(os.path.join(d, "texture_assets/blackwing_hud/bw_hud_plate_c.png"), "rb") as fh:
            b = fh.read()
        self.assertEqual(b[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">II", b[16:24]), (64, 16))

    def test_gdt_entries(self):
        H.export(dict(VALS), perks=12, say=lambda s: None)
        gdt = read(os.path.join(T.out_root(), "hud", "source_data", "blackwing_hud.gdt"))
        self.assertTrue(gdt.startswith("{"))
        self.assertEqual(gdt.count("{"), gdt.count("}"))
        self.assertIn('"i_bw_hud_plate" ( "image.gdf" )', gdt)
        self.assertIn('"bw_hud_plate" ( "material.gdf" )', gdt)
        self.assertIn('"baseImage" "texture_assets\\blackwing_hud\\bw_hud_plate_c.png"', gdt)
        self.assertIn('"colorMap" "i_bw_hud_plate"', gdt)
        self.assertIn('"materialType" "2d_blend"', gdt)
        self.assertNotIn("{IMAGE}", gdt)
        self.assertNotIn("zm_outbreak_bp_jugg", gdt)

    @unittest.skipIf(LuaRuntime is None, "lupa not installed")
    def test_lua_runs_on_mock_lui_without_new_globals(self):
        r = H.export(dict(VALS), perks=12, say=lambda s: None)
        lua = LuaRuntime()
        lua.execute(LUA_MOCK)
        before = set(lua.eval("(function() local k = {} for n in pairs(_G) do k[#k + 1] = n end return k end)()").values())
        lua.execute(read(r["lua"]))
        after = set(lua.eval("(function() local k = {} for n in pairs(_G) do k[#k + 1] = n end return k end)()").values())
        self.assertEqual(after - before, set(), "the BO3 Lua made new globals")
        lua.execute("ROOT = CoD.BlackwingHudBo3.new(nil, 0)")
        texts = set(lua.eval("(function() local t = {} for _, e in ipairs(MOCK_MADE) do if e.text then t[#t + 1] = e.text end end return t end)()").values())
        self.assertTrue({"ZOMBIES", "HITS", "24", "2 / 3", "TEST MODE"} <= texts, texts)
        self.assertEqual(lua.eval("ROOT.alpha"), 1)          # HUD visible bit set -> shown
        x1, y1, x2, y2 = lua.eval("{CoD.BlackwingHudBo3.perkCell(1, 1)}").values()
        self.assertAlmostEqual(x2 - x1, VALS["perkrow"]["size"] * 2 / 3, places=0)


# ============================================================================================ Sound
def tiny_wav(path, secs=0.1):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(b"\x00\x00" * int(48000 * secs))


class SoundBo3(TmpOut):
    def slots_json(self, extra=()):
        a = os.path.join(self.tmp, "a.wav")
        b = os.path.join(self.tmp, "b.wav")
        tiny_wav(a)
        tiny_wav(b)
        ed0 = {"volume_db": 0.0, "trim_start": 0.0, "trim_len": 0.0, "fade_out": 0.0, "normalize": False}
        slots = [
            {"id": "round_start", "kind": "music", "mode": "hook", "alias": "bw_snd_round_start", "hook": "round_start",
             "to": "all", "source": a, "edit": dict(ed0)},
            {"id": "perk_jugg", "kind": "short", "mode": "hook", "alias": "bw_snd_perk_jugg", "hook": "perk", "to": "self",
             "match": "specialty_armorvest", "source": b, "edit": dict(ed0, volume_db=-3.0)},
            {"id": "gone", "kind": "short", "mode": "hook", "hook": "box", "source": os.path.join(self.tmp, "nope.wav")},
            {"id": "empty", "kind": "short", "mode": "hook", "hook": "box", "source": ""},
        ] + list(extra)
        p = os.path.join(self.tmp, "sounds.json")
        with open(p, "w", encoding="utf-8") as fh:
            json.dump({"slots": slots}, fh)
        return p, a

    def test_export_alias_csv_szc_and_files(self):
        p, a = self.slots_json()
        r = S.export(sounds_json=p, say=lambda s: None)
        d = r["out"]
        ff = S.ffmpeg()
        self.assertEqual(r["skipped"], 2)
        self.assertEqual(r["aliases"], 2 if ff else 1)
        csvp = os.path.join(d, "sound", "aliases", "blackwing_sounds.csv")
        with open(csvp, encoding="utf-8", newline="") as fh:
            rows = list(csv.reader(fh))
        self.assertEqual(rows[0], S.owner_header())
        self.assertTrue(all(len(x) == len(rows[0]) for x in rows))
        hdr = rows[0]
        first = dict(zip(hdr, rows[1]))
        self.assertEqual(first["Name"], "bw_snd_round_start")
        self.assertEqual(first["FileSpec"], "blackwing\\bw_snd_round_start.wav")
        self.assertEqual(first["Template"], "UIN_MOD")
        out_wav = os.path.join(d, "sound_assets", "blackwing", "bw_snd_round_start.wav")
        with open(a, "rb") as x, open(out_wav, "rb") as y:
            self.assertEqual(x.read(), y.read(), "a plain .wav must be copied byte for byte")
        for row in rows[1:]:
            spec = dict(zip(hdr, row))["FileSpec"]
            self.assertTrue(os.path.isfile(os.path.join(d, "sound_assets", spec)), spec)
        if ff:
            with wave.open(os.path.join(d, "sound_assets", "blackwing", "bw_snd_perk_jugg.wav")) as w:
                self.assertEqual((w.getframerate(), w.getsampwidth()), (48000, 2))
        szc = json.loads(read(os.path.join(d, "sound", "zoneconfig", "blackwing_sounds_szc_sources.json")))
        self.assertEqual(szc, [{"Type": "ALIAS", "Name": "blackwing_sounds", "Filename": "blackwing_sounds.csv", "Specs": []}])
        gsc = read(os.path.join(d, "scripts", "zm", "zm_blackwing_sounds_bo3.gsc"))
        self.assertEqual(gsc.count("{"), gsc.count("}"))
        self.assertIn('level.bw_snd_alias["round_start"] = "bw_snd_round_start";', gsc)
        self.assertIn('bw_on_level_notify( "start_of_round", "round_start" )', gsc)
        self.assertEqual(r["budget"]["verdict"], "SAFE")
        self.assertIn("Wire yourself", read(os.path.join(d, "README.txt")) if ff else "Wire yourself")

    def test_split_past_rows_per_csv(self):
        a = os.path.join(self.tmp, "a.wav")     # slots_json writes it
        p, a = self.slots_json([{"id": "round_end", "kind": "music", "mode": "hook", "hook": "round_end", "source": a}])
        old = S.ROWS_PER_CSV
        S.ROWS_PER_CSV = 1
        try:
            r = S.export(sounds_json=p, convert=False, say=lambda s: None)
        finally:
            S.ROWS_PER_CSV = old
        self.assertEqual([c["rows"] for c in r["csv"]], [1, 1])   # no ffmpeg asked: the edited slot is a problem
        self.assertEqual([c["name"] for c in r["csv"]], ["blackwing_sounds", "blackwing_sounds_2"])
        self.assertEqual(len(r["problems"]), 1)
        szc = json.loads(read(os.path.join(r["out"], "sound", "zoneconfig", "blackwing_sounds_szc_sources.json")))
        self.assertEqual([s["Filename"] for s in szc], ["blackwing_sounds.csv", "blackwing_sounds_2.csv"])
        self.assertIn('level.bw_snd_alias["round_end"] = "bw_snd_round_end";', read(
            os.path.join(r["out"], "scripts", "zm", "zm_blackwing_sounds_bo3.gsc")))

    def test_budget_bo3_rows(self):
        p = os.path.join(self.tmp, "big.csv")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("Name,FileSpec\n" + "".join("a%d,x.wav\n" % i for i in range(4100)))
        r = sound_budget.bo3_alias_check([p])
        self.assertEqual(r["verdict"], "TOO BIG")
        self.assertEqual(r["files"][0]["rows"], 4100)
        self.assertEqual(sound_budget.bo3_alias_check([])["verdict"], "SAFE")


# ============================================================================================ Weapons
class WeaponBo3(TmpOut):
    def setUp(self):
        super().setUp()
        self._map = W.MAP_JSON
        W.MAP_JSON = os.path.join(self.tmp, "weapon_map.json")

    def tearDown(self):
        W.MAP_JSON = self._map
        super().tearDown()

    def test_build_map_mapped_unmapped_override(self):
        data = {"guns": [
            {"key": "a", "bo3_id": "ar_standard", "our_name": "A", "bo7_stems": ["sat_ar_kite"]},
            {"key": "b", "bo3_id": "bo7_thing", "our_name": "B", "bo7_stems": ["sat_x"]},
            {"key": "c", "bo3_id": "ray_gun:WW", "our_name": "C", "bo7_stems": ["sat_ar_kite"]},
            {"key": "d", "bo3_id": "nope", "our_name": "D", "bo7_stems": []},
        ]}
        m = W.build_map(data, {"ar_standard", "ray_gun", "smg_standard"}, {"overrides": {"d": "smg_standard"}})
        self.assertEqual(m["guns"]["a"]["bo3"], "ar_standard")
        self.assertEqual(m["guns"]["b"]["bo3"], "")
        self.assertEqual(m["guns"]["c"]["bo3"], "ray_gun")            # ":WW" tag dropped
        self.assertEqual(m["guns"]["d"], dict(m["guns"]["d"], bo3="smg_standard", **{"from": "override"}))
        self.assertEqual(m["by_bo7_stem"]["sat_ar_kite"], ["ar_standard", "ray_gun"])
        self.assertEqual([u["key"] for u in m["unmapped"]], ["b"])
        self.assertEqual(m["overrides"], {"d": "smg_standard"})

    def test_export_table_prefab_and_lists(self):
        r = W.export("zm_battlefront_outbreak", say=lambda s: None)
        d = r["out"]
        tp = os.path.join(d, "gamedata", "weapons", "zm", r["table"])
        with open(tp, encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        owner_rows, owner_p = W.owner_rows()
        if owner_p:
            with open(owner_p, encoding="utf-8-sig") as fh:
                self.assertEqual(fh.readline().strip().split(","), list(rows[0].keys()))
        names = [x["weapon_name"] for x in rows]
        self.assertEqual(len(names), len(set(names)), "a weapon twice in the table")
        known, _ = W.known_bo3()
        self.assertTrue(set(names) <= known)
        self.assertEqual(sorted(x["weapon_name"] for x in rows if x["in_box"] == "TRUE" and x["weapon_name"] in r["box"]),
                         sorted(r["box"]))
        for x in rows:
            self.assertIn(x["class"], W.BO3_CLASSES | {""}, x["weapon_name"])
        m = json.loads(read(W.MAP_JSON))
        self.assertEqual(m["counts"]["guns"], m["counts"]["mapped"] + m["counts"]["unmapped"])
        for k in r["unmapped"]:
            self.assertEqual(m["guns"][k]["bo3"], "")
            self.assertNotIn(k, names)
        # wall-buy prefab parses with the Map Maker's own .map reader
        import export_to_bo3 as E
        text = read(os.path.join(d, "map_source", "_prefabs", "blackwing", "bw_wallbuys.map"))
        self.assertTrue(text.startswith("iwmap 4"))
        self.assertEqual(text.count("{"), text.count("}"))
        _hdr, ents = E.parse_map(text)
        wall_names = set()
        for e in ents:
            kv = dict(e["keys"])
            mdl = kv.get("model", "")
            if mdl.startswith("_prefabs/zm/zm_core/spawnable_weapon_"):
                wall_names.add(mdl.rsplit("spawnable_weapon_", 1)[1][:-4])
            if kv.get("targetname") == "weapon_upgrade":
                wall_names.add(kv.get("zombie_weapon_upgrade"))
        self.assertEqual(wall_names, set(r["walls"]))
        self.assertEqual(read(os.path.join(d, "zone_lines.txt")).strip(), "stringtable,gamedata/weapons/zm/" + r["table"])
        for f in ("box_list.txt", "wall_list.txt", "unmapped.txt", "README.txt"):
            self.assertTrue(os.path.isfile(os.path.join(d, f)), f)


# ============================================================================================ switches
class Switches(unittest.TestCase):
    def test_each_tool_has_target_and_bo7_is_default(self):
        for name, marker in (("hud_maker.pyw", "write_bo3"), ("sound_maker.pyw", "export_bo3"), ("weapon_maker.pyw", "export_bo3")):
            t = read(os.path.join(TOOLS, name))
            # 12-01 claude-cod-coverage: the choices + default come from data\\game_targets.json (BO7 unless the
            # Studio's game tab asks for another; tests\\test_cod_coverage.py checks that default)
            self.assertTrue('self.v_target = tk.StringVar(value="BO7")' in t or "GT.initial_target(" in t, name)
            self.assertTrue('values=("BO7", "BO3")' in t or "GT.labels_for(" in t, name)
            self.assertIn("def " + marker, t, name)

    def test_out_dir_never_cleans_outside_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["BW_BO3_EXPORT_OUT"] = tmp
            try:
                with self.assertRaises(RuntimeError):
                    T.out_dir(os.path.join("..", os.path.basename(tmp) + "_x"))
            finally:
                os.environ.pop("BW_BO3_EXPORT_OUT", None)


if __name__ == "__main__":
    unittest.main()
