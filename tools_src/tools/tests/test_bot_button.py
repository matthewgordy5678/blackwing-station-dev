"""test_bot_button.py - the small BOTS button in the Zombies lobby (blackwing_playerbots_post.lua), with a pretend game.
    BW_BOT_LUA=<folder> tests a draft instead of the installed file. Writes nothing."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import relic_maker_core as RM  # noqa: E402

DIR = os.environ.get("BW_BOT_LUA") or os.path.join(RM.MOD, "lua")
MOCK = r"""
LIVE, STACK, PARTY, ASKED, LOGS = {}, {}, 1, {}, {}
CLUA = { PushXHash = function(s) return "#" .. s end }
xhash = CLUA.PushXHash
Dvar = { GetDvarString = function() return "" end }
Engine = { InFrontend = function() return FRONT end, ExecNow = function() end }
FRONT = true
KRONOS = { log = function(s) LOGS[#LOGS + 1] = s end }
GameModesUtils = { ["#0x589367a5b3c4aa7f"] = function() return true end }
Lobby = { GetMemberCount = function() return PARTY end, AddBots = function(_, n) ASKED[#ASKED + 1] = n; PARTY = PARTY + n; return true end,
  RemoveBot = function() PARTY = PARTY - 1 end }
local function el(kind)
  local e = { kind = kind, kids = {} }
  function e:SetAnchorsAndPosition(_, _, _, _, l, r, t, b) self.l, self.r, self.t, self.b = l, r, t, b end
  for _, n in ipairs({ "SetRGB", "SetAlpha", "SetFont", "SetFontSize", "SetAlignment", "setPriority", "SetHandleMouse", "setFocusable", "addEventHandler" }) do e[n] = function() end end
  function e:setText(s) self.s = s end
  function e:addElement(c) c.parent = self; self.kids[#self.kids + 1] = c end
  function e:getParent() return self.parent end
  function e:closeTree() if self.parent then for i, k in ipairs(self.parent.kids) do if k == self then table.remove(self.parent.kids, i) break end end end end
  function e:Wait() local a = {}; NEXT = a; return a end
  return e
end
ROOT = el("root")
LUI = { UIElement = { new = function() return el("el") end }, UIImage = { new = function() return el("box") end },
  UIStyledText = { new = function() return el("text") end }, UIButton = { new = function() return el("btn") end },
  GetRoot = function() return ROOT end, FlowManager = { IsInStack = function(h) return STACK[h] == true end } }
function TICK(n) for _ = 1, n do local a = NEXT; a.onComplete() end end
function TEXTS() local o = {}; local function w(e) if e.s then o[#o + 1] = e.s end; for _, k in ipairs(e.kids) do w(k) end end; w(ROOT); return table.concat(o, "|") end
"""


class T(unittest.TestCase):
    def setUp(self):
        self.L = RM.lua_runtime()
        self.L.execute(MOCK)
        self.src = RM.read(os.path.join(DIR, "blackwing_playerbots_post.lua"))
        self.L.execute(self.src)
        self.tick(8)

    def tick(self, n=8):
        self.L.globals().TICK(n)

    def texts(self):
        return self.L.globals().TEXTS()

    def click(self, x, y):
        r = self.L.eval("function(x, y) return BLACKWING_PLAYERBOTS.click(x, y) end")(x, y)
        self.tick(4)
        return r

    def test_small_open_close(self):
        self.assertEqual(self.texts(), "BOTS: 0   +")
        self.assertFalse(self.click(1600, 580))               # nothing where the big box was
        self.assertTrue(self.click(1820, 538))
        self.assertIn("ADD 4 BOTS", self.texts())
        self.assertIn("TEAM SIZE +10", self.texts())
        self.assertTrue(self.click(1850, 538))                # CLOSE X
        self.assertEqual(self.texts(), "BOTS: 0   +")

    def test_not_over_other_menus(self):
        self.L.execute('STACK["#RelicSelectMenu"] = true')
        self.tick()
        self.assertEqual(self.texts(), "")
        self.assertFalse(self.click(1820, 538))
        self.L.execute('STACK = {}; BLACKWING_MENU = { open = true }')
        self.tick()
        self.assertEqual(self.texts(), "")
        self.L.execute("BLACKWING_MENU.open = false")
        self.tick()
        self.assertIn("BOTS", self.texts())
        self.L.execute("FRONT = false")
        self.tick()
        self.assertEqual(self.texts(), "")

    def test_menu_rows(self):
        f = self.L.eval("function(d) return BLACKWING_PLAYERBOTS.menuBots(d) end")
        for _ in range(3):
            f(1)
        self.assertEqual(self.L.eval("BLACKWING_PLAYERBOTS.want"), 3)
        self.tick(200)
        self.assertEqual(self.L.eval("PARTY"), 4)
        self.assertIn("BOTS: 3", self.texts())
        f(-1)
        self.assertEqual(self.L.eval("PARTY"), 3)
        self.assertEqual(self.L.eval("BLACKWING_PLAYERBOTS.menuBotsVal()"), "2")

    def test_hide_and_reload(self):
        self.assertTrue(self.L.eval("BLACKWING_PLAYERBOTS.toggleBox()"))
        self.tick()
        self.assertEqual(self.texts(), "")
        self.L.execute(self.src)                              # a Lua reload keeps it hidden and leaves no second box
        self.tick()
        self.assertEqual(self.texts(), "")
        self.L.execute("BLACKWING_PLAYERBOTS.toggleBox()")
        self.tick()
        self.L.execute(self.src)
        self.tick()
        self.assertEqual(self.texts(), "BOTS: 0   +")


if __name__ == "__main__":
    unittest.main()
