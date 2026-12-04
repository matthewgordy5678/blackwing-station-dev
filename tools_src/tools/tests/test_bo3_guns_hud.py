"""bw_guns_hud_post.lua against a small copy of BO7's HUD data (no game), and the facts / script of the BO3 guns."""
import os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
LUA = r'D:\zm_bo7_staging\mods\bw_guns_hud\lua\bw_guns_hud_post.lua'
MOCK = r'''
dv, clock, logs = {}, nil, {}
Dvar = { GetDvarString = function(k) return dv[k] end, SetDvarString = function(k, v) dv[k] = v end }
CLUA = { PushXHash = function(s) return "h:" .. s end, PushXHashDvar = function(s) return s end }
front = false
Engine = { InFrontend = function() return front end }
KRONOS = { H = function(s) return s end, log = function(s) logs[#logs + 1] = s end }
WEAPON = { none = "none" }
local C = {}
C.__index = C
function C:GetValue(c) return self.v end
function C:SetValue(c, v) self.v = self.num and (type(v) == "boolean" and (v and 1 or 0) or tonumber(v)) or v; writes = (writes or 0) + 1; for _, f in ipairs(self.subs) do f(self.v) end end
function C:GetModel(c) return self end
function C:AddSubscriber(e, c, f) self.subs[#self.subs + 1] = f end
function ds(v, num) return setmetatable({ v = v, num = num, subs = {} }, C) end
W = { clipAmmoRightDisplay = ds(7, true), clipAmmoLeftDisplay = ds(0, true), stockAmmoCount = ds(40, true), clipAmmoMax = ds(8, true), ammoFeedFromStock = ds(0, true), name = ds("akita"), displayName = ds(12345) }
DataSources = { alwaysLoaded = { player = { currentWeapon = W } } }
LABEL, TIER = ds("Echo 12"), ds(0, true)
_DataSources = { ["08a25107b54a1a2f"] = { ["4580fab03b7eb9c0"] = { ["a55a4e6de0bb623a"] = { ["455f116bf695c8f6"] = LABEL } } },
  ["08f73707b5922e00"] = { ["95ee2f82995715a1"] = { ["4580fab03b7eb9c0"] = { ["a0b610205f2c6e01"] = { ["b9be8bf7eb142070"] = TIER } } } } }
local E = {}
E.__index = function(_, k) return E[k] or function() end end
function E:Wait(ms) clock = {}; return clock end
function E:SubscribeToModel(m, f) m.subs[#m.subs + 1] = f end
function E:setText(t) self.t = t; texts = texts or {}; texts[#texts + 1] = t end
local new = { new = function() return setmetatable({}, E) end }
LUI = { UIElement = new, UIStyledText = new, GetRoot = function() return new.new() end }
function step() local c = clock; c.onComplete() end
function seen() return W.clipAmmoRightDisplay:GetValue(0), W.stockAmmoCount:GetValue(0), LABEL:GetValue(0), TIER:GetValue(0), W.name:GetValue(0) end
'''


@unittest.skipUnless(os.path.isfile(LUA), 'the staged HUD mod is not here')
class Hud(unittest.TestCase):
    def setUp(self):
        import lupa
        self.L = lupa.LuaRuntime()
        self.L.execute(MOCK)
        with open(LUA, encoding='utf-8') as f:
            self.L.execute(f.read())
        self.g = self.L.globals()

    def see(self):
        return tuple(self.g.seen())

    def gun(self, t):
        self.g.dv['bw_rg_hud'] = t
        self.g.step()

    def test_picture_and_back(self):
        self.L.execute("""
W.image = ds("stock")
local Img = {}; Img.__index = Img
function Img:setImage(m) self.m = m end
function Img:SetAlpha(a) self.a = a end
IMG, LIVE = setmetatable({ a = 0 }, Img), setmetatable({ a = 1 }, Img)
ICON = { heldImageDataSource = W.image, _imageName = "bo7_gun", _weaponRenderIconUpdateSuccess = true, ["dbff4cc56c2092f0"] = IMG, ["090ec91eb9e7dd84"] = LIVE }
OTHER = { heldImageDataSource = ds("x"), getNextSibling = function() return ICON end }
local top = { getFirstChild = function() return OTHER end }
LUI.GetRoot = function() return { getFirstChild = function() return top end } end
RegisterMaterial = function(n) return "M:" .. n end
""")
        g = self.g
        self.gun('on|Thundergun|2|12|2|0|t|3|thundergun')
        self.assertEqual((g.IMG.m, g.IMG.a, g.LIVE.a), ('M:bw_gi_thundergun', 1, 0))
        g.LIVE.a = 1                                                            # BO7 paints its own again: ours is back at the next look
        g.step()
        self.assertEqual(g.LIVE.a, 0)
        self.gun('')
        self.assertEqual((g.IMG.m, g.IMG.a, g.LIVE.a), ('M:bo7_gun', 0, 1))

    def test_nothing_out(self):
        self.g.step()
        self.assertEqual(self.see(), (7, 40, 'Echo 12', 0, 'akita'))
        self.assertIsNone(self.g.writes)

    def test_show_upgrade_and_back(self):
        self.gun('on|Thundergun|2|14|2|0|t|3')
        self.assertEqual(self.see(), (2, 14, 'Thundergun', 0, 'akita'))
        self.gun('on|Zeus Cannon|4|24|4|1|t|3')
        self.assertEqual(self.see(), (4, 24, 'Zeus Cannon', 1, 'akita'))
        n = self.g.writes
        self.g.step(), self.g.step()
        self.assertEqual(self.g.writes, n)                                   # no endless writing
        self.gun('')
        self.assertEqual(self.see(), (7, 40, 'Echo 12', 0, 'akita'))
        self.assertIsNone(self.L.eval('rawget(W.stockAmmoCount, "GetValue")'))
        self.assertEqual(self.g.W.displayName.v, 12345)                      # not text: never touched

    def test_bo7_writes_meanwhile(self):
        self.gun('on|Ray Gun|20|160|20|0|r|0')
        self.L.execute('W.stockAmmoCount:SetValue(0, 33); LABEL:SetValue(0, "Pistol")')
        self.assertEqual(self.see()[:3], (20, 160, 'Ray Gun'))
        self.g.step()
        self.assertEqual(self.L.eval('W.stockAmmoCount.v'), 160)
        self.gun('')
        self.assertEqual(self.see()[:3], (7, 33, 'Pistol'))                  # BO7's newest values

    def test_none_weapon(self):
        self.g.step()
        self.L.execute('W.name.v = "none"')
        self.gun('on|Ray Gun|20|160|20|0|r|0')
        self.assertEqual(self.see()[4], 'akita')
        self.L.execute('W.name:SetValue(0, "pistol")')
        self.g.step()
        self.assertEqual(self.see()[4], 'pistol')
        self.gun('')
        self.assertEqual(self.see()[4], 'pistol')

    def test_modes_and_menu(self):
        self.g.dv['bw_rg_hudmode'] = '3'
        self.gun('on|Ray Gun|20|160|20|0|r|0')
        self.assertEqual(self.see()[0], 7)
        self.assertIn('20 / 160', list(self.g.texts.values()))
        self.g.dv['bw_rg_hudmode'] = '1'
        self.g.step()
        self.assertEqual(self.see()[0], 20)
        self.g.front = True
        self.g.step()
        self.assertEqual(self.see()[0], 7)

    def test_file_runs_again(self):
        self.gun('on|Ray Gun|20|160|20|0|r|0')
        with open(LUA, encoding='utf-8') as f:
            self.L.execute(f.read())
        self.assertEqual(self.see()[0], 20)
        self.gun('')
        self.assertEqual(self.see()[:3], (7, 40, 'Echo 12'))
        self.assertFalse([x for x in self.g.logs.values() if 'error' in x])


class Facts(unittest.TestCase):
    def test_all_guns(self):
        import bo3_gun_stats as S, bo3_weapon_pack as W
        r = S.read()
        self.assertEqual(set(r), {k for p in W.PACKS.values() for k in p})
        t = r['thundergun']
        self.assertEqual((t['name'], t['clip'], t['reserve'], t['pap_name']), ('Thundergun', 2, 14, 'Zeus Cannon'))
        for k, e in r.items():
            self.assertTrue(e['clip'] >= 1 and e['pap_clip'] >= 1, k)
            for f in ('name', 'pap_name'):
                self.assertTrue(e[f].isascii() and '|' not in e[f] and '"' not in e[f], k)
                self.assertIn(f, e['source'], k)
            self.assertLess(len('on|%s|9999|9999|9999|1|a|99' % e['pap_name']), 250)


if __name__ == '__main__':
    unittest.main()
