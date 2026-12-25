"""the corner map in a real Lua with a small stand-in for the game, and the own picture of a map. Run: py -3.12 -B test_own_map_minimap.py"""
import json, os, sys, tempfile, unittest
import lupa
from PIL import Image
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
import own_map_mini as M
ROW = {'img': 'x', 'px': 64, 'x0': -100.0, 'y1': 100.0, 's': .32, 'b': [-90.0, -90.0, 90.0, 90.0]}
FRAME = {'head': 0x6b3f1d, 'line': 0xffd34d, 'text': 0xfff1c2, 'arrow': 0xe8231a, 'back': 0xe9d3a0}
WORLD = '''
dv = { bw_om_pos = "zm_a 0 0 0 90 1" }; timers = {}; said = {}; all = {}
local function el() local e = { kids = {}, a = 1 }; all[#all+1] = e
  function e:SetAnchorsAndPosition(a, b, c, d, l, r, t, u) self.l, self.r, self.t, self.u = l, r, t, u end
  function e:SetHandleMouse() end function e:setPriority() end function e:addElement(x) self.kids[#self.kids+1] = x; x.dad = self end function e:getParent() return self.dad end
  function e:closeTree() self.dad = nil; self.gone = true end function e:setImage(m) self.img = m end function e:SetRGB(c) self.rgb = c end function e:SetAlpha(a) self.a = a end
  function e:SetFont() end function e:SetFontSize() end function e:SetAlignment() end function e:setText(t) self.text = t end function e:SetZRotation(z) self.z = z end
  function e:SetUMin(v) self.u0 = v end function e:SetUMax(v) self.u1 = v end function e:SetVMin(v) self.v0 = v end function e:SetVMax(v) self.v1 = v end
  function e:Wait() local t = {}; timers[#timers+1] = t; return t end return e end
root = el(); LUI = { GetRoot = function() return root end, UIElement = { new = el }, UIImage = { new = el }, UIStyledText = { new = el } }
KRONOS = { log = function(s) said[#said+1] = s end }; RegisterMaterial = function(n) return n end; FONT_HANDLE = {}
Dvar = { GetDvarString = function(k) return dv[k] end }; Engine = { InFrontend = function() return false end }
function step() local t = timers; timers = {}; for _, x in ipairs(t) do x.onComplete() end end
function rgb(c) local n = 0; for _, e in ipairs(all) do if e.rgb == c and not e.gone then n = n + 1 end end return n end
function pic(n) for _, e in ipairs(all) do if e.img == n and e.dad and e.dad.dad then return e end end end
'''


class Corner(unittest.TestCase):
    def show(s, row):
        with open(H + '/own_map_minimap_template.lua', encoding='utf-8') as f: t = f.read().replace('--PACKS', M.lua_pack('zm_a', {'title': 'Toontown', 'mini': row}))
        L = lupa.LuaRuntime(); L.execute(WORLD); L.execute(t); L.execute('step()'); g = L.globals(); s.assertEqual([x for x in g.said.values() if 'error' in x], []); return L, g

    def test_the_usual_colours_without_a_frame(s):
        _L, g = s.show(ROW); p = g.pic('x'); s.assertEqual((g.rgb(0x070a10), g.rgb(0xff6a1a), g.rgb(0xffe14d)), (1, 3, 1)); s.assertIsNone(p.u0); s.assertEqual((p.l, p.r), (0, 308))

    def test_frame_and_zoom_in_the_corner(s):
        L, g = s.show({**ROW, 'zoom': 2, 'frame': FRAME}); p = g.pic('x')
        s.assertEqual((g.rgb(0x6b3f1d), g.rgb(0xffd34d), g.rgb(0xe9d3a0), g.rgb(0xe8231a), g.rgb(0x070a10)), (1, 14, 1, 1, 0))
        s.assertAlmostEqual(p.u1 - p.u0, .5); s.assertAlmostEqual(p.u0, .25); s.assertEqual((p.dad.l, p.dad.t), (36, 24))
        L.execute('BLACKWING_OWN_MINIMAP.toggle("t")'); s.assertEqual(g.pic('x').r, 760)          # F10: the big one


class Own(unittest.TestCase):
    def test_a_map_brings_its_picture(s):
        with tempfile.TemporaryDirectory() as t:
            os.makedirs(t + '/images'); to = t + '/images/bw_own_zm_a_mini.png'; s.assertIsNone(M.own(to)); os.makedirs(t + '/own_mini')
            Image.new('RGB', (64, 64), (9, 8, 7)).save(t + '/own_mini/x.png')
            with open(t + '/own_mini/m.mini.json', 'w') as f: json.dump({**ROW, 'zoom': 2, 'frame': FRAME}, f)
            r = M.make({}, None, to); s.assertEqual((r['img'], r['zoom'], r['frame']['line']), ('bw_own_zm_a_mini', 2, 0xffd34d))
            with Image.open(to) as im: s.assertEqual(im.getpixel((0, 0)), (9, 8, 7, 255))
            with open(t + '/own_mini/m.mini.json', 'w') as f: json.dump({**ROW, 'px': 65}, f)
            s.assertRaises(ValueError, M.own, to)


if __name__ == '__main__': unittest.main()
