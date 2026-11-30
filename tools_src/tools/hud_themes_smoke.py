"""Mock-LUI smoke test for kronos\\mods\\blackwing_hud_styles (11 Kronos HUD themes).

Loads every lua\\bw_hud_*_post.lua into one Lua 5.1 state (lupa) with a strict mock of the
BO7 LUI calls Kronos itself uses, then for every registered theme calls build(ctrl, id) the way
Kronos's zmHud.build does, attaches the result to a fake HUD, and ticks the Wait() timers.

Scenarios
  full   : all engine globals present (fonts, _PT, data sources with values)
  bare   : no LUI.UIText, no FONT_HANDLE, no _PT, no DataSources / _DataSources / WEAPON
  late   : RegisterMaterial returns nil for the first 2 s (pictures load late in Kronos)
  edge   : weapon none, fed-from-stock, dual wield, round 15, round 0 -> 3, rebuild + detach

Strict mock: unknown widget methods do not exist (calling one outside pcall throws),
SetRGB/SetAlpha need the duration argument, setImage needs a material, positions must be numbers.

Run:  python hud_themes_smoke.py            (Python with lupa; Lua 5.1 runtime)
Exit code 0 = every build() returned an element in every scenario and no theme logged an error.
"""
import os
import sys
import glob

import lupa.lua51 as lupa51

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
MOD = os.path.join(bw_paths.kronos_mods(), "blackwing_hud_styles")
if len(sys.argv) > 1:
    MOD = sys.argv[1]
IMAGES = sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(MOD, "images", "*.png")))
FILES = sorted(glob.glob(os.path.join(MOD, "lua", "bw_hud_*_post.lua")))

MOCK = r"""
local SCN = ...
local IMAGES = {}
for _, n in ipairs(SCN.images) do IMAGES[n] = true end
IMAGES["uie_t7_core_hud_mapwidget_panelglow"] = true
IMAGES["soe_white"] = true

T = { now = 0, waits = {}, logs = {}, themes = {}, problems = {}, missing = {}, texts = {}, imgs = 0, elems = 0, matCalls = 0 }
local T = T
local function problem(s) T.problems[#T.problems + 1] = s end

-- ---------------------------------------------------------------- elements
local function isnum(v) return type(v) == "number" and v == v and v ~= math.huge and v ~= -math.huge end
local Common, ImageM, TextM = {}, {}, {}
local function mk(kind)
  local methods = kind == "image" and ImageM or (kind == "text" and TextM or nil)
  local e = { __kind = kind, __children = {}, __alpha = 1 }
  setmetatable(e, { __index = function(t, k)
    if methods and methods[k] then return methods[k] end
    return Common[k]
  end })
  T.elems = T.elems + 1
  return e
end
local function need(cond, msg)
  if cond then return end
  local i = debug.getinfo(3, "Sl")
  local at = i and (tostring(i.short_src) .. ":" .. tostring(i.currentline)) or "?"
  local key = at .. " " .. msg
  if not T.seen then T.seen = {} end
  if not T.seen[key] then T.seen[key] = true; problem(key) end
  error(msg, 3)
end
function Common.SetAnchorsAndPosition(self, la, ra, ta, ba, l, r, t, b, ms, ease)
  for i, v in ipairs({ la, ra, ta, ba, l, r, t, b }) do need(isnum(v), "SetAnchorsAndPosition arg " .. i .. " not a number: " .. tostring(v)) end
  if ms ~= nil then need(isnum(ms), "SetAnchorsAndPosition duration") end
  self.__pos = { la, ra, ta, ba, l, r, t, b }
end
function Common.addElement(self, c)
  need(type(c) == "table" and c.__kind, "addElement: not an element")
  if c.__parent then c:RemoveFromParent() end
  c.__parent = self
  table.insert(self.__children, c)
end
function Common.addElementBefore(self, sib)
  need(type(sib) == "table" and sib.__parent, "addElementBefore")
  local p = sib.__parent
  self.__parent = p
  table.insert(p.__children, 1, self)
end
function Common.RemoveFromParent(self)
  local p = self.__parent
  if not p then return end
  for i, c in ipairs(p.__children) do if c == self then table.remove(p.__children, i) break end end
  self.__parent = nil
end
function Common.getParent(self) return self.__parent end
function Common.getFirstChild(self) return self.__children[1] end
function Common.SetAlpha(self, a, ms, ease)
  need(isnum(a), "SetAlpha alpha not a number: " .. tostring(a))
  need(isnum(ms), "SetAlpha needs a duration")
  self.__alpha = a
end
function Common.SetRGB(self, c, ms)
  need(isnum(c), "SetRGB colour not a number: " .. tostring(c))
  need(isnum(ms), "SetRGB needs a duration")
  self.__rgb = c
end
function Common.SetScale(self, s, ms) need(isnum(s), "SetScale") end
function Common.SetZRotation(self, z, ms) need(isnum(z), "SetZRotation") end
function Common.SetYRotation(self, y, ms) need(isnum(y), "SetYRotation") end
function Common.SetHorizontalPivot(self, v) end
function Common.SetVerticalPivot(self, v) end
function Common.SetStyleClass(self, v) end
function Common.SubscribeToModel(self, model, fn)
  need(type(fn) == "function", "SubscribeToModel fn")
  T.subs = (T.subs or 0) + 1
end
function Common.Wait(self, ms)
  need(isnum(ms), "Wait ms")
  local anim = {}
  T.waits[#T.waits + 1] = { at = T.now + ms, anim = anim, el = self }
  return anim
end
function ImageM.setImage(self, m, ms)
  need(m ~= nil and m ~= false, "setImage with nil material")
  need(isnum(ms), "setImage needs a duration")
  self.__mat = m
  T.imgs = T.imgs + 1
end
function ImageM.SetBlendMode(self, m) end
function ImageM.SetWipeFillX(self, v, ms) end
function ImageM.SetWipeFillY(self, v, ms) end
function TextM.setText(self, s)
  need(type(s) == "string", "setText needs a string, got " .. type(s))
  self.__text = s
  if s ~= "" then T.texts[s] = true end
end
function TextM.SetFont(self, f) need(f ~= nil, "SetFont nil") end
function TextM.SetFontSize(self, s) need(isnum(s), "SetFontSize not a number: " .. tostring(s)) end
function TextM.SetMinFontSize(self, s) need(isnum(s), "SetMinFontSize") end
function TextM.SetAlignment(self, a) need(a ~= nil, "SetAlignment nil") end
function TextM.SetWordWrap(self, v) end

local function class(kind) return { new = function() return mk(kind) end } end
local HUDROOT = mk("element")
LUI = {
  UIElement = class("element"), UIImage = class("image"), UIStyledText = class("text"),
  EASING = { linear = 1, outQuadratic = 2 }, Alignment = { Left = 0, Center = 1, Right = 2 },
  GetRoot = function() return HUDROOT end,
}
if SCN.uitext then LUI.UIText = class("text") end
BLEND_MODE = { addWithAlpha = 1, multiply = 2 }

-- ---------------------------------------------------------------- materials
CLUA = { PushXHashAsset = function(n) return { asset = n } end }
function RegisterMaterial(a)
  T.matCalls = T.matCalls + 1
  local n = type(a) == "table" and a.asset or a
  if type(n) ~= "string" then return nil end
  if n:sub(1, 7) == "bw_hud_" and not IMAGES[n] then T.missing[n] = true; return nil end
  if T.lateUntil and T.now < T.lateUntil then return nil end
  if n:sub(1, 3) == "op:" or IMAGES[n] then return { mat = n } end
  return nil
end

-- ---------------------------------------------------------------- data sources
local V = SCN.values or {}
local function node(key)
  local n = {}
  return setmetatable(n, { __index = function(t, k)
    if k == "GetValue" then return function(self, ctrl) return V[key] end end
    if k == "GetModel" then return function(self, ctrl) return { model = key } end end
    if k == "AddSubscriber" then return function(self, el, ctrl, fn) T.subs = (T.subs or 0) + 1 end end
    if k == "GetCountValue" then return function() return 0 end end
    if k == "GetDataSourceAtIndex" then return function() return nil end end
    local child = node(tostring(k))
    rawset(t, k, child)
    return child
  end })
end
function T.makeData()
  _DataSources = node("_ds")
  DataSources = node("ds")
  WEAPON = { none = "none" }
  OPERATOR = setmetatable({}, { __index = function() return function(ref) return "op:" .. tostring(ref) end end })
end
if SCN.data then T.makeData() end
function T.clearData() _DataSources, DataSources, WEAPON, OPERATOR = nil, nil, nil, nil end
if SCN.fonts then FONT_HANDLE = { PrimaryBold = "pb", TertiaryMedium = "tm", SecondaryRegular = "sr", PrimaryRegular = "pr" } end
if SCN.pt then _PT = SCN.pt end
Engine = { InFrontend = function() return false end }

-- ---------------------------------------------------------------- KRONOS
KRONOS = {
  H = function(hex, n) return "#" .. tostring(hex) end,
  log = function(s) T.logs[#T.logs + 1] = tostring(s) end,
  gametype = function() return "zm_rb" end,
  mode = function() return "zm" end,
  map = function() return "zm_sat_firefly" end,
  libs = {},
  hud = { themes = {} },
}
KRONOS.provide = function(name, lib) KRONOS.libs[name] = lib end
KRONOS.require = function(name) return KRONOS.libs[name] end
KRONOS.hud.registerTheme = function(t)
  if type(t) ~= "table" then error("theme must be a table", 2) end
  for _, f in ipairs({ "name", "desc", "preview", "gumGlow", "refHex" }) do
    if type(t[f]) ~= "string" then error("theme field " .. f .. " must be a string", 2) end
  end
  if type(t.id) ~= "number" then error("theme id must be a number", 2) end
  if type(t.build) ~= "function" then error("theme build must be a function", 2) end
  if not t.refHex:match("^%x+$") or #t.refHex ~= 16 then error("refHex must be 16 hex digits", 2) end
  if t.gumColor ~= nil and type(t.gumColor) ~= "number" then error("gumColor must be a number", 2) end
  table.insert(KRONOS.hud.themes, t)
  T.themes[#T.themes + 1] = t
end

function T.tick(ms)
  local target = T.now + ms
  while true do
    local best, bi
    for i, w in ipairs(T.waits) do if w.at <= target and (not best or w.at < best.at) then best, bi = w, i end end
    if not best then break end
    table.remove(T.waits, bi)
    T.now = best.at
    local f = best.anim.onComplete
    if type(f) == "function" then
      local ok, e = pcall(f)
      if not ok then problem("timer callback threw: " .. tostring(e)) end
    end
  end
  T.now = target
end
function T.attach(el) HUDROOT:addElement(el) end
function T.count(el, kind)
  local n, withImg, noImg, texts = 0, 0, 0, 0
  local function walk(e)
    n = n + 1
    if e.__kind == "image" then if e.__mat then withImg = withImg + 1 else noImg = noImg + 1 end end
    if e.__kind == "text" and e.__text and e.__text ~= "" then texts = texts + 1 end
    for _, c in ipairs(e.__children) do walk(c) end
  end
  walk(el)
  return n, withImg, noImg, texts
end
function T.pending(el)
  local n = 0
  for _, w in ipairs(T.waits) do n = n + 1 end
  return n
end
"""

BASE_VALUES = {
    "#20fb205381cdb07d": 7,          # round
    "#bdf0226c0a2dac34": "1,250",     # score
    "#455f116bf695c8f6": "Krig 6",    # weapon label
    "#8c7e9f83af1a970f": 2,           # offhand count
    "#b9be8bf7eb142070": 1,           # pap tier
    "name": "sat_ar_kiwi",
    "clipAmmoRightDisplay": 24, "clipAmmoLeftDisplay": 0, "stockAmmoCount": 120, "clipAmmoMax": 30,
    "ammoFeedFromStock": False,
    "health": 120, "maxHealth": 150, "armor": 0.3, "level": 1, "armorPlateCount": 2,
    "gamerTag": "Survivor_1", "operatorRef": "op_mason",
}


def pc(G, f, *a):
    r = G.pcall(f, *a)
    if not isinstance(r, tuple):
        r = (r,)
    return (r + (None, None))[:2]


def run(scn_name, scn, edits=None):
    lua = lupa51.LuaRuntime(unpack_returned_tuples=True)
    G = lua.globals()
    before = set(str(k) for k in G.keys())
    tscn = lua.table_from({
        "images": lua.table_from(IMAGES),
        "uitext": scn.get("uitext", True), "fonts": scn.get("fonts", True),
        "pt": scn.get("pt", 1), "data": scn.get("data", True),
        "values": lua.table_from(scn.get("values", BASE_VALUES)),
    })
    lua.execute(MOCK, tscn)
    T = G.T
    mocks = set(str(k) for k in G.keys())
    mocks |= {"DataSources", "_DataSources", "WEAPON", "OPERATOR"}  # T.makeData() may add these later
    results = {}
    report = []
    for f in FILES:
        src = open(f, encoding="utf-8").read()
        res = G.loadstring(src, "=" + os.path.basename(f))
        fn, err = (res if isinstance(res, tuple) else (res, None))
        if fn is None:
            report.append("LOAD FAIL %s: %s" % (os.path.basename(f), err))
            continue
        ok, e = pc(G, fn)
        if not ok:
            report.append("RUN FAIL %s: %s" % (os.path.basename(f), e))
    after_load = set(str(k) for k in G.keys())
    leaked = sorted(after_load - mocks)
    if leaked:
        report.append("NEW GLOBALS after load: %s" % leaked)
    themes = list(T.themes.values())
    ids = [t.id for t in themes]
    refs = [t.refHex for t in themes]
    if len(set(ids)) != len(ids) or len(set(refs)) != len(refs):
        report.append("DUPLICATE theme id/refHex")
    for t in themes:
        if t.preview not in IMAGES:
            report.append("%s: preview image %s missing" % (t.name, t.preview))
    for t in themes:
        logs0 = len(T.logs)
        if scn.get("data_late"):
            T.clearData()
        if scn.get("late"):
            T.lateUntil = T.now + 2000
        ok, root = pc(G, t.build, 0, "#loadout")
        r = {"ok": bool(ok) and root is not None and lua.eval("function(e) return type(e)=='table' and e.__kind ~= nil end")(root)}
        if not r["ok"]:
            r["err"] = str(root)
        else:
            T.attach(root)
            T.tick(300)
            if scn.get("data_late"):
                T.makeData()
            T.tick(scn.get("run_ms", 20000))
            n, withImg, noImg, texts = T.count(root)
            r.update(n=n, img=withImg, noimg=noImg, texts=texts)
            if scn.get("detach"):
                waits0 = len(list(T.waits.values()))
                ok2, root2 = pc(G, t.build, 0, "#loadout")
                if not ok2 or root2 is None:
                    r["ok"] = False
                    r["err"] = "rebuild: %s" % root2
                else:
                    T.attach(root2)
                    root.RemoveFromParent(root)
                    T.tick(30000)
                    r["waits_after_detach"] = len(list(T.waits.values()))
        errs = [l for l in list(T.logs.values())[logs0:] if " err" in l or "threw" in l]
        r["errs"] = errs
        results[t.name] = r
    leaked2 = sorted(set(str(k) for k in G.keys()) - mocks)
    if leaked2:
        report.append("NEW GLOBALS after build/ticks: %s" % leaked2)
    probs = list(T.problems.values())
    if probs:
        report.extend("PROBLEM " + p for p in probs[:20])
    missing = sorted(str(k) for k in T.missing.keys())
    if missing:
        report.append("MISSING IMAGES: %s" % missing)
    return themes, results, report


def main():
    scenarios = [
        ("full", {}),
        ("bare", {"uitext": False, "fonts": False, "pt": None, "data": False}),
        ("late", {"late": True}),
        ("datalate", {"data": False, "data_late": True}),
        ("edge", {"values": dict(BASE_VALUES, **{"#20fb205381cdb07d": 15, "name": "none", "clipAmmoLeftDisplay": 12,
                                                  "ammoFeedFromStock": True, "#bdf0226c0a2dac34": 123456789}),
                  "detach": True}),
        ("dual", {"values": dict(BASE_VALUES, **{"#20fb205381cdb07d": 0, "clipAmmoLeftDisplay": 12, "clipAmmoRightDisplay": 0,
                                                  "stockAmmoCount": 0, "health": 0})}),
    ]
    failed = 0
    full = {}
    for name, scn in scenarios:
        themes, results, report = run(name, scn)
        print("=== scenario %s: %d themes registered" % (name, len(themes)))
        for line in report:
            print("  " + line)
            failed += 1
        for tname, r in results.items():
            if not r["ok"]:
                print("  FAIL  %-26s build threw: %s" % (tname, r.get("err")))
                failed += 1
                continue
            extra = ""
            if "waits_after_detach" in r:
                extra = " timers-left=%d" % r["waits_after_detach"]
            status = "ok  " if not r["errs"] else "WARN"
            print("  %s  %-26s elems=%-4d images=%-4d blank-images=%-3d texts=%-3d%s" % (
                status, tname, r["n"], r["img"], r["noimg"], r["texts"], extra))
            for e in r["errs"][:6]:
                print("          log: " + e[:200])
            if r["errs"]:
                failed += 1
            if name == "full":
                full[tname] = r
                if r["noimg"]:
                    print("          %d picture element(s) never got a picture" % r["noimg"])
                    failed += 1
            if name == "datalate" and tname in full and (r["texts"] < full[tname]["texts"] or r["img"] < full[tname]["img"]):
                print("          data that appears after build not shown: %d texts / %d pictures vs %d / %d" % (r["texts"], r["img"], full[tname]["texts"], full[tname]["img"]))
                failed += 1
            if name == "late" and tname in full and r["noimg"] > full[tname]["noimg"]:
                print("          late pictures not re-applied: %d blank vs %d" % (r["noimg"], full[tname]["noimg"]))
                failed += 1
    print("RESULT: %s (%d issue lines)" % ("PASS" if failed == 0 else "FAIL", failed))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
