"""class page Lua in a made-up menu: the picked BO3 gun is on the loadout card, a second press keeps it, a BO7 gun takes it away"""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import class_page_core as C

FAKE = r'''
logs, texts, dv = {}, {}, {}
local E = {}; E.__index = E
function new() local e = setmetatable({kids = {}, wait = {}}, E); return e end
for _, n in ipairs({"SetAnchorsAndPosition","SetHandleMouse","SetRGB","SetAlpha","SetFont","SetFontSize","SetWordWrap","setPriority"}) do E[n] = function() end end
function E:addElement(x) x.parent = self; self.kids[#self.kids + 1] = x end
function E:getParent() return self.parent end
function E:closeTree() self.closed = true; self.parent = nil end
function E:setText(s) self.text = s; texts[#texts + 1] = s end
function E:setImage(m) self.img = m end
function E:isInFocus() return self.focus == true end
function E:GetCurrentMenu() return menu end
function E:Wait() return self.wait end
function E:GetDataSource() return nil end
root, menu = new(), new()
LUI = { UIElement = { new = new }, UIImage = { new = new }, UIStyledText = { new = new }, GetRoot = function() return root end }
xhash = function(s) return (s:gsub("^0x", "")) end
xhashdvar, xhashasset = function(s) return s end, function(s) return s end
KRONOS = { log = function(s) logs[#logs + 1] = s end, H = function(s) return s end }
Dvar = { GetDvarString = function(n) return dv[n] or "" end, SetDvarString = function(n, v) dv[n] = v end }
RegisterMaterial = function(n) return "mat_" .. n end
Game = { fd36e3caf4f0d8db = function() return 7 end }; Enum = { aac7e3ce067d9a9f = { ["08f73707b5922e00"] = 7 } }
LOADOUT = { ["2a4a8b69a4073ac3"] = function() end }
bo7press = 0
WeaponBuildUtils = { ["0f10cd1fb74b5f06"] = function() end, ["d886552636b57fe9"] = function() end, ["6bf4c7030b0349b9"] = function() bo7press = bo7press + 1 end }
MenuBuilder = { BuildRegisteredType = function(id) local w = new(); if id == "d8b3e6ff32574935" then w.dffe6b31b90089d5 = new() end; return w end }
function tick() local t = root.kids[1]; t.wait.onComplete() end
'''


class Loadout(unittest.TestCase):
    def test_card(self):
        from lupa.luajit21 import LuaRuntime
        r = LuaRuntime()
        r.execute(FAKE)
        r.execute(C.lua([['raygun_x', 'wonder', 'Ray Gun X', 'About it'], ['dg2_x', 'wonder', 'Wunder X', 'About that']]))
        r.execute('''
        w = MenuBuilder.BuildRegisteredType("d8b3e6ff32574935"); menu:addElement(w); card = w.dffe6b31b90089d5
        btn = new(); btn._weaponSlot = 0; btn.weaponData = { bwgun = "raygun_x", bwrow = { "raygun_x", "wonder", "Ray Gun X", "About it" } }
        press = WeaponBuildUtils["6bf4c7030b0349b9"]; pick = BLACKWING_CLASS_PAGE.pick
        tick(); n0 = #card.kids; press(btn, 0); press(btn, 0); p2 = pick(); tick(); n1 = #card.kids; m0 = #menu.kids
        card.focus = true; tick(); tick(); m1 = #menu.kids; side = menu.kids[m1]; card.focus = false; tick(); gone = side.closed
        btn.weaponData = { bundleData = {} }; press(btn, 0); p3 = pick(); tick(); cardgone = card.kids[1].closed
        all = table.concat(texts, "|"); l = table.concat(logs, "; ")''')
        g = r.globals()
        assert g.n0 == 0 and g.p2 == 'raygun_x' and g.n1 == 1, (g.n0, g.p2, g.n1, g.l)
        assert 'RAY GUN X' in g.all
        assert g.m1 == g.m0 + 1 and g.gone, g.l
        assert g.p3 is None and g.bo7press == 1 and g.cardgone


if __name__ == '__main__':
    unittest.main()
