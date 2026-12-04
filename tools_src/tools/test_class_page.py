"""class_page_core: tabs, the generated Lua (run in a small stand-in of BO7's UI), install/remove with backup"""
import os, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import class_page_core as C

FAKE = r'''
KRONOS = { H = function(h) return h end, log = function(s) LOG = (LOG or "") .. s .. "\n" end }
DV = "a=1;"
Dvar = { GetDvarString = function() return DV end, SetDvarString = function(_, v) DV = v end }
Game = { ["fd36e3caf4f0d8db"] = function() return ZM end }
Enum = { ["aac7e3ce067d9a9f"] = { ["08f73707b5922e00"] = 1 } }
ZM = 1
LOADOUT = { ["2a4a8b69a4073ac3"] = function(c, rows) SEEN = rows end }
WeaponBuildUtils = { ["0f10cd1fb74b5f06"] = function(b) FILLED = b end, ["d886552636b57fe9"] = function() end, ["6bf4c7030b0349b9"] = function(b) PRESSED = b end }
RegisterMaterial = function(n) return "mat:" .. tostring(n) end
local function txt() return { setText = function(s, t) s.t = t end, SetAlpha = function() end, setImage = function(s, m) s.m = m end } end
function button(i)
  local ds = { ["83cf8e8f9081468b"] = { i = i, GetValue = function(s) return s.i end } }
  ds["4171ce3b7cadb207"] = { ["2d21d7cd66bd5a5d"] = { GetValue = function() return "BO7 NAME" end } }
  return { ds = ds, GetDataSource = function(s) return s.ds end, GetCurrentMenu = function() return MENU end, ["c602170082c1a2ba"] = txt(), ["5e89f5c50101416c"] = txt(),
    ["e8ddc90a9d7c709d"] = { ["9ffb910c4a01af30"] = txt() }, ["258ad76260a9f4a1"] = { ["769aaa25ebc27642"] = txt() } }
end
MENU = { _weaponSlot = 0 }
function rowsOf(ref) return { { ["e960b8e9adb741b0"] = true }, { bundleData = { ["89e9c01960f4c582"] = ref }, isUnlocked = true } } end
'''


class T(unittest.TestCase):
    def lua(self):
        from lupa.luajit21 import LuaRuntime
        L = LuaRuntime()
        L.execute(FAKE)
        L.execute(C.lua(C.rows(data="-")))
        return L

    def test_every_gun_has_a_tab(self):
        self.assertEqual(set(C.cats(data="-")), set(C.all_guns()))
        self.assertEqual(len(C.rows(data="-")), len(C.all_guns()))
        self.assertTrue(set(C.START) == {c for c, _ in C.CATS})

    def test_move(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x", "c.json")
            C.move("mp40", "ar", p)
            C.move("raygun", "none", p)
            r = {x[0]: x[1] for x in C.rows(data=p)}
            self.assertEqual(r["mp40"], "ar")
            self.assertNotIn("raygun", r)
            self.assertRaises(ValueError, C.move, "mp40", "nowhere", p)
            self.assertRaises(ValueError, C.move, "nogun", "ar", p)

    def test_rows_go_into_the_right_tab(self):
        L = self.lua()
        for ref, n in (("sat_ww_raygun", 19), ("sat_sm_x", 15), ("sat_sh_x", 6), ("sat_me_x", 5)):
            L.execute('LOADOUT["2a4a8b69a4073ac3"](0, rowsOf("%s"))' % ref)
            self.assertEqual(L.eval("#SEEN"), 2 + 1 + n, ref)
        L.execute('ZM = 2 LOADOUT["2a4a8b69a4073ac3"](0, rowsOf("sat_ww_raygun"))')
        self.assertEqual(L.eval("#SEEN"), 2, "only in Zombies")

    def test_paint_press_and_reuse_of_a_button(self):
        L = self.lua()
        L.execute('LOADOUT["2a4a8b69a4073ac3"](0, rowsOf("sat_ww_raygun")) b = button(4) W = WeaponBuildUtils W["0f10cd1fb74b5f06"](b, 0)')
        name = 'b["c602170082c1a2ba"].t'
        self.assertEqual(L.eval(name), "Ray Gun")
        L.execute('W["6bf4c7030b0349b9"](b, 0)')
        self.assertEqual(L.eval("DV"), "a=1;bwgun=raygun.0;")
        self.assertIsNone(L.eval("PRESSED"), "BO7 must not equip the borrowed gun")
        self.assertEqual(L.eval('b["e8ddc90a9d7c709d"]["9ffb910c4a01af30"].t'), "EQUIPPED")
        L.execute('b.ds["83cf8e8f9081468b"].i = 5 W["0f10cd1fb74b5f06"](b, 0)')
        self.assertEqual(L.eval(name), "Ray Gun Mark II")
        L.execute('b.ds["83cf8e8f9081468b"].i = 2 W["0f10cd1fb74b5f06"](b, 0)')
        self.assertEqual(L.eval(name), "BO7 NAME")
        L.execute('W["6bf4c7030b0349b9"](b, 0)')
        self.assertEqual(L.eval("DV"), "a=1;bwgun=none.0;", "a BO7 gun takes ours out")
        self.assertIsNotNone(L.eval("PRESSED"))

    def test_put_and_remove_keep_a_backup(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(C, "bo7_running", return_value=False):
            src, mods, bak = (os.path.join(d, x) for x in ("s/" + C.MOD, "mods", "bak"))
            os.makedirs(src), os.makedirs(os.path.join(mods, C.MOD))
            open(os.path.join(src, "new"), "w").close(), open(os.path.join(mods, C.MOD, "old"), "w").close()
            to, old = C.put(src, mods, bak)
            self.assertEqual(os.listdir(to), ["new"])
            self.assertEqual(os.listdir(old), ["old"])
            self.assertEqual(C.remove(mods, bak), [C.MOD])
            self.assertFalse(os.path.exists(to))
        with mock.patch.object(C, "bo7_running", return_value=True):
            self.assertRaises(RuntimeError, C.remove)


if __name__ == "__main__":
    unittest.main()
