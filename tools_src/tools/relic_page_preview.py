r"""relic_page_preview.py - draws the real relic page Lua (blackwing_cursed_holocrons_post.lua) to a picture, without BO7.
    py -3.12 tools\relic_page_preview.py <out.png> [--page <lua>] [--hunt <lua>] [--found 0110...] [--eq 01...] [--group 1]
             [--focus n] [--rewards] [--bg <screenshot>]
The game's own parts are only the background picture; fonts are close, not the same."""
import argparse
import os
import re
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import relic_maker_core as RM  # noqa: E402

MENU = ""          # another blackwing_menu_post.lua (a draft)
MOCK = r'''
local out = {}
function MOCK_OUT() return out end
local dv = { kronos_bo6_var = START }
Dvar = { GetDvarString = function(k) return dv[k] end, SetDvarString = function(k, v) dv[k] = v end }
CLUA = { PushXHash = function(s) return "#" .. s end }
xhash = CLUA.PushXHash
FONT_HANDLE = { PrimaryBold = "bold", TertiaryMedium = "thin" }
function RegisterMaterial(n) return n end
local function el(kind)
  local e = { kind = kind, a = 1, rgb = 0xffffff }
  function e:SetAnchorsAndPosition(_, _, _, _, l, r, t, b) self.l, self.r, self.t, self.b = l, r, t, b end
  function e:SetRGB(c) self.rgb = c end
  function e:SetAlpha(a) self.a = a end
  function e:SetFont(f) self.font = f end
  function e:SetFontSize(s) self.size = s end
  function e:SetAlignment(a) self.align = a end
  function e:setText(s) self.s = s end
  function e:setImage(m) self.img = m end
  function e:setPriority() end
  function e:SetHandleMouse() end
  function e:addEventHandler() end
  function e:addElement(c) if c.kind ~= "el" and c.kind ~= "btn" then out[#out + 1] = c end end
  function e:closeTree() for i = #out, 1, -1 do out[i] = nil end end
  return e
end
LUI = { UIElement = { new = function() return el("el") end }, UIImage = { new = function() return el("box") end },
  UIStyledText = { new = function() return el("text") end }, UIButton = { new = function() return el("btn") end },
  FlowManager = { IsInStack = function() return true end } }
MenuBuilder = { BuildRegisteredType = function() local m = el("el"); MENU = m; return m end }
local errs = {}
KRONOS = { log = function(s) errs[#errs + 1] = s end }
function MOCK_LOG() return table.concat(errs, "\n") end
local sel = {}
BLACKWING_MENU = { holocrons = { items = HOLO, rewards = REWARDS, selected = function(h) return sel[h.id] == true end,
  select = function(h, on) sel[h.id] = on end,
  points = function() local p, n = 0, 0; for _, h in ipairs(HOLO) do if sel[h.id] then p = p + h.pts; n = n + 1 end end; return p, n end } }
'''


def tables():
    """HOLOCRONS + rewards out of the menu Lua"""
    s = RM.read(MENU or RM.LUA_MENU)
    a = s.index("local HOLOCRONS = {")
    b = s.index("local function getAllPerks")
    return s[a:b].replace("local HOLOCRONS", "HOLO").replace("local HOLO_TIER_REWARDS", "REWARDS")


def run(page, huntlua, start):
    L = RM.lua_runtime()
    L.execute(tables())
    L.globals().START = start
    L.execute(MOCK)
    m = re.search(r"local RELIC_WORKS = (\{.*?\})", RM.read(RM.LUA_MENU), re.S)
    if m:
        L.execute("BLACKWING_MENU.RELIC_WORKS = " + m.group(1))
    L.execute(RM.read(RM.LUA_CATALOG))
    if huntlua:
        L.execute(huntlua)
    L.execute(page)
    L.execute('MenuBuilder.BuildRegisteredType("RelicSelectMenu")')
    return L


def click(L, x, y):
    return L.eval("function(x, y) return BLACKWING_CURSED_HOLOCRONS.click(x, y) end")(x, y)


def paint(L, dst, bg=None, fmt=None):
    im = Image.open(bg).convert("RGB").resize((1920, 1080), Image.LANCZOS) if bg else Image.new("RGB", (1920, 1080), "#070b16")
    im = im.convert("RGBA")
    F = {}

    def font(bold, size):
        k = (bold, size)
        if k not in F:
            F[k] = ImageFont.truetype(r"C:\Windows\Fonts\%s.ttf" % ("bahnschrift" if bold else "segoeui"), max(7, int(size * .95)))
        return F[k]
    items = L.eval("MOCK_OUT()")
    for i in range(1, len(items) + 1):
        e = items[i]
        l, r, t, b = e.l, e.r, e.t, e.b
        c = int(e.rgb)
        rgb = (c >> 16 & 255, c >> 8 & 255, c & 255)
        if e.kind == "box" and e.img:
            p = os.path.join(RM.RELIC_DIR, "draft", "images", str(e.img) + ".png")       # new pictures that are not installed yet
            if not os.path.isfile(p):
                p = os.path.join(RM.IMAGES, str(e.img) + ".png")
            if not os.path.isfile(p):
                p = os.path.join(RM.RELIC_DIR, "art", str(e.img) + ".png")
            if not os.path.isfile(p):
                print("missing picture", e.img)
                continue
            pic = Image.open(p).convert("RGBA").resize((int(r - l), int(b - t)), Image.LANCZOS)
            im.alpha_composite(pic, (int(l), int(t)))
        elif e.kind == "box":
            im.alpha_composite(Image.new("RGBA", (max(1, int(r - l)), max(1, int(b - t))), rgb + (int(255 * e.a),)), (int(l), int(t)))
        else:
            d = ImageDraw.Draw(im)
            f = font(e.font != "thin", e.size or 12)
            w = d.textlength(str(e.s), font=f)
            x = (l + r - w) / 2 if e.align == 1 else l
            if w > r - l + 2:
                print("text wider than its box (%d > %d): %s" % (w, r - l, e.s))
            d.text((x, t), str(e.s), font=f, fill=rgb + (255,))
    im.convert("RGB").save(dst, fmt)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--page", default=os.path.join(RM.MOD, "lua", "blackwing_cursed_holocrons_post.lua"))
    a.add_argument("--hunt", default="")
    a.add_argument("--found", default="")
    a.add_argument("--eq", default="")
    a.add_argument("--click", default="", help="x,y;x,y ... clicks before the picture")
    a.add_argument("--bg", default="")
    a.add_argument("--menu", default="", help="another blackwing_menu_post.lua (a draft) for the reward texts")
    a.add_argument("--bo7", default="", help="points of BO7's own relics, as the last match saved them")
    o = a.parse_args()
    global MENU
    MENU = o.menu
    if o.hunt:
        h = RM.read(o.hunt)
    else:
        import relic_hunt_core as RH
        h = RH.lua_text(RH.load())
    L = run(RM.read(o.page), h, "bwhero=1;bwrel=%s.%s.0.0;" % (o.found or "0", o.eq or "0"))
    if o.bo7:
        L.execute('Dvar.SetDvarString("bw_ph_bo7", "%s")' % int(o.bo7))
        L.execute('for _ = 1, 1 do Dvar.SetDvarString("#bw_ph_bo7", "%s") end' % int(o.bo7))
    for c in [c for c in o.click.split(";") if c]:
        click(L, *[float(v) for v in c.split(",")])
    err = L.eval("MOCK_LOG()")
    paint(L, o.out, o.bg or None)
    print(err)
    return 1 if "could not" in err else 0


if __name__ == "__main__":
    sys.exit(main())
