-- Blackwing HUD style "t5" (Black Ops 1 zombies look), ported from the BO3 mod's T5Hud.
-- Kronos HUD theme "BLACK OPS 1": pick it in the game's HUD option. Self-contained, no new globals.
do
  -- ---------------------------------------------------------------- theme plumbing (hud2, same in every style file)
  -- Pictures load late in Kronos: pic() remembers each element's picture, retries the ones that were not
  -- ready on the next ticks, and re-applies all of them 1.5 s, 5 s and 15 s after build. Failed lookups are
  -- never cached. startLoop() runs the 100 ms update; a newer build of this theme stops the old loop and a
  -- detached HUD only polls once a second.
  local PICS, PICS_LATE, MATCACHE, BUILD_GEN = {}, {}, {}, {}
  local function freshMat(name)
    local reg = rawget(_G, "RegisterMaterial")
    if type(reg) ~= "function" then return nil end
    local cl = rawget(_G, "CLUA")
    local toAsset = rawget(_G, "xhashasset") or (type(cl) == "table" and cl.PushXHashAsset)
    local ok, m = pcall(function()
      if type(toAsset) == "function" then return reg(toAsset(name)) end
      return reg(name)
    end)
    if ok and m then return m end
    return nil
  end
  local function lazyMat(name)
    if type(name) ~= "string" then return nil end
    local m = MATCACHE[name]
    if m then return m end
    m = freshMat(name)
    if m then MATCACHE[name] = m end
    return m
  end
  local function pic(e, name)
    if e == nil or type(name) ~= "string" then return nil end
    PICS[e] = name
    local m = lazyMat(name)
    if m and pcall(function() e:setImage(m, 0) end) then
      PICS_LATE[e] = nil
      return m
    end
    PICS_LATE[e] = true
    return nil
  end
  local function repic(all)
    if all then MATCACHE = {} end
    local list = {}
    for e in pairs(all and PICS or PICS_LATE) do list[#list + 1] = e end
    for _, e in ipairs(list) do
      local n = PICS[e]
      if n then pic(e, n) else PICS_LATE[e] = nil end
    end
  end
  local function newText()
    local L = rawget(_G, "LUI")
    local cls = type(L) == "table" and (rawget(L, "UIStyledText") or L.UIStyledText or L.UIText)
    if type(cls) ~= "table" or type(cls.new) ~= "function" then error("no LUI text widget", 0) end
    return cls.new()
  end
  local function fontSize(n)
    local pt = tonumber(rawget(_G, "_PT")) or 1
    return (tonumber(n) or 0) * pt
  end
  local REPIC_AT = { [1500] = true, [5000] = true, [15000] = true }
  local function startLoop(root, ctrl, step, logf)
    BUILD_GEN[ctrl] = (BUILD_GEN[ctrl] or 0) + 1
    local gen = BUILD_GEN[ctrl]
    local timer = LUI.UIElement.new()
    pcall(function() timer:SetHandleMouse(false) end)
    root:addElement(timer)
    local lastErr, elapsed, seen = nil, 0, false
    local function loop()
      if BUILD_GEN[ctrl] ~= gen then return end
      local okP, par = pcall(function() return root:getParent() end)
      local attached = okP and par ~= nil
      if attached then seen = true end
      local away = seen and not attached
      if not away then
        if type(step) == "function" then
          local ok, e = pcall(step)
          if not ok and tostring(e) ~= lastErr then lastErr = tostring(e); pcall(logf, "update err " .. lastErr) end
        end
        elapsed = elapsed + 100
        if elapsed % 500 == 0 and elapsed <= 30000 and next(PICS_LATE) ~= nil then pcall(repic, false) end
        if REPIC_AT[elapsed] then pcall(repic, true) end
      end
      local okW, anim = pcall(function() return timer:Wait(away and 1000 or 100) end)
      if okW and anim then anim.onComplete = function() pcall(loop) end end
    end
    loop()
  end
  local function freshBuild()
    PICS, PICS_LATE = setmetatable({}, { __mode = "k" }), setmetatable({}, { __mode = "k" })
  end
  -- ---------------------------------------------------------------- end theme plumbing
  local STYLE = "t5"
  local C = rawget(_G, "CLUA")
  local XH = rawget(_G, "xhash") or rawget(_G, "PushXHash") or (type(C) == "table" and C.PushXHash)
  local XHD = rawget(_G, "xhashdvar") or rawget(_G, "PushXHashDvar") or (type(C) == "table" and C.PushXHashDvar)

  local function L(s)
    pcall(function() KRONOS.log("hud t5: " .. tostring(s)) end)
  end
  local function get(o, k)
    if o == nil then return nil end
    local ok, v = pcall(function() return o[k] end)
    if ok and v ~= nil then return v end
    if type(XH) == "function" and type(k) == "string" then
      local ok2, v2 = pcall(function() return o[XH(k)] end)
      if ok2 then return v2 end
    end
    return nil
  end
  local function call(o, k, ...)
    local f = get(o, k)
    if type(f) == "function" then return f(o, ...) end
  end
  local function invoke(o, k, ...)
    local f = get(o, k)
    if type(f) == "function" then return f(...) end
  end
  local function HX(hex)
    local K = rawget(_G, "KRONOS")
    if K and type(K.H) == "function" then return K.H(hex) end
    return nil
  end

  local function readDvar(name)
    if type(XHD) ~= "function" then return nil end
    local ok, v = pcall(function() return invoke(rawget(_G, "Dvar"), "GetDvarString", XHD(name)) end)
    if ok and v ~= nil then return tostring(v) end
    return nil
  end
  local function inMatch()
    local ok, v = pcall(function() return invoke(rawget(_G, "Engine"), "InFrontend") end)
    return ok and v == false
  end
  local function isZombies()
    local K = rawget(_G, "KRONOS")
    local ok, gt = pcall(function() return K.gametype() end)
    if ok and type(gt) == "string" and gt ~= "" then return gt:lower():find("zm", 1, true) ~= nil end
    return true
  end
  local function hudRoot()
    local lui = rawget(_G, "LUI")
    local f = get(get(lui, "UIRoot"), "GetRootForControllerIndex")
    if type(f) == "function" then local ok, r = pcall(f, 0); if ok and r then return r end end
    f = get(lui, "GetRoot")
    if type(f) == "function" then local ok, r = pcall(f); if ok and r then return r end end
    return nil
  end

  local function mat(n) return lazyMat(n) end -- failed lookups are not cached (pictures load late)
  local function rgb(r, g, b) return math.floor(r * 255 + 0.5) * 65536 + math.floor(g * 255 + 0.5) * 256 + math.floor(b * 255 + 0.5) end
  local CHALK = rgb(0.41, 0, 0)
  local WHITE, RED = rgb(1, 1, 1), rgb(1, 0.24, 0.22)
  local SCORE_TEXT = rgb(0.85, 0.85, 0.85)

  -- data (same paths the bo3_hud kit uses)
  local function roundDs()
    return _DataSources[HX("08f73707b5922e00")][HX("95ee2f82995715a1")][HX("6e99a8003d10ccb8")][HX("20fb205381cdb07d")]
  end
  local function scoreDs()
    return _DataSources[HX("95ee2f82995715a1")][HX("75a5fb9b890ad416")][HX("bdf0226c0a2dac34")]
  end
  local function weapon()
    local ok, w = pcall(function() return DataSources.alwaysLoaded.player.currentWeapon end)
    if ok then return w end
    return nil
  end
  local function value(fn)
    local ok, v = pcall(function() return fn():GetValue(0) end)
    if ok then return v end
    return nil
  end

  -- drawing helpers
  local function passive(e) pcall(call, e, "SetHandleMouse", false); pcall(call, e, "setFocusable", false) end
  local function elem(p, kind)
    local e = kind == "UIStyledText" and newText() or LUI[kind].new()
    passive(e)
    p:addElement(e)
    return e
  end
  -- anchored to the screen's bottom-left (bl) or bottom-right (br), 1920x1080 units
  local function place(e, corner, l, r, t, b)
    if corner == "bl" then e:SetAnchorsAndPosition(0, 1, 1, 0, l, r, t, b)
    else e:SetAnchorsAndPosition(1, 0, 1, 0, l, r, t, b) end
  end
  local function image(p, name, corner, l, r, t, b, col)
    local e = elem(p, "UIImage")
    place(e, corner, l, r, t, b)
    pic(e, name)
    if col then e:SetRGB(col, 0) end
    return e
  end
  local function font()
    local fonts = rawget(_G, "FONT_HANDLE")
    return get(fonts, "SecondaryRegular") or get(fonts, "TertiaryMedium") or get(fonts, "PrimaryRegular")
  end
  local function align(name, n)
    local a = get(get(rawget(_G, "LUI"), "Alignment"), name)
    return a ~= nil and a or n
  end
  -- text with a 2px black drop shadow, like T5's *Shadow labels
  local function label(p, corner, l, r, t, b, size, al, col)
    local o = {}
    local function one(dx, c)
      local e = elem(p, "UIStyledText")
      place(e, corner, l + dx, r + dx, t + dx, b + dx)
      local f = font()
      if f then pcall(call, e, "SetFont", f) end
      pcall(call, e, "SetFontSize", fontSize(size))
      pcall(call, e, "SetAlignment", al)
      e:SetRGB(c, 0)
      return e
    end
    o.shadow = one(2, 0)
    o.face = one(0, col)
    o.last = nil
    function o.set(s, c)
      s = tostring(s or "")
      if s ~= o.last then
        o.last = s
        pcall(call, o.shadow, "setText", s)
        pcall(call, o.face, "setText", s)
      end
      if c then o.face:SetRGB(c, 0) end
    end
    return o
  end

  local S = { on = false, ticks = 0, hidden = {}, scanCool = 0 }

  local function build(root)
    local layer = LUI.UIElement.new()
    layer.id = "bw_hud_t5_layer"
    layer:SetAnchorsAndPosition(0, 0, 0, 0, 0, 0, 0, 0)
    passive(layer)
    pcall(call, layer, "setPriority", 900)
    root:addElement(layer)
    local u = { layer = layer }
    -- round: T5Round Chalks1 (-8,87 / -101,-6 at 720p) and Chalks2 95px further, x1.5
    u.chalk1 = image(layer, "bw_hud_t5_chalk1", "bl", 24, 166, -152, -9, CHALK)
    u.chalk2 = image(layer, "bw_hud_t5_chalk1", "bl", 166, 309, -152, -9, CHALK)
    u.roundText = label(layer, "bl", 24, 424, -150, -12, 120, align("Left", 0), CHALK)
    u.chalk1:SetAlpha(0, 0)
    u.chalk2:SetAlpha(0, 0)
    -- score: T5ClientScore ScoreBG (-155,-4 / -168,-127.5 at 720p), x1.5
    u.scoreBg = image(layer, "bw_hud_t5_scorebar", "br", -232, -6, -252, -191, rgb(0.45, 0, 0))
    u.score = label(layer, "br", -228, -24, -244, -198, 34, align("Right", 2), SCORE_TEXT)
    -- ammo: clip / stock in the bottom-right corner
    u.ammo = label(layer, "br", -420, -24, -150, -96, 46, align("Right", 2), WHITE)
    u.weapon = label(layer, "br", -520, -24, -92, -62, 24, align("Right", 2), WHITE)
    S.ui, S.root = u, root
    L("built")
  end

  local function setRound(n)
    local u = S.ui
    n = math.floor(tonumber(n) or 0)
    if n == S.round then return end
    S.round = n
    local c1 = n >= 1 and n <= 10 and math.min(n, 5) or 0
    local c2 = n >= 6 and n <= 10 and n - 5 or 0
    if c1 > 0 then pic(u.chalk1, "bw_hud_t5_chalk" .. c1) end
    if c2 > 0 then pic(u.chalk2, "bw_hud_t5_chalk" .. c2) end
    u.chalk1:SetAlpha(c1 > 0 and 1 or 0, 0)
    u.chalk2:SetAlpha(c2 > 0 and 1 or 0, 0)
    u.roundText.set(n > 10 and tostring(n) or "")
  end

  local function update()
    local u = S.ui
    setRound(value(roundDs))
    local sc = value(scoreDs)
    if sc ~= nil then u.score.set(tostring(sc):match("(%d[%d,]*)%s*$") or tostring(sc)) end
    local W = weapon()
    local ref = W and value(function() return W.name end)
    local none = ref == nil or (rawget(_G, "WEAPON") and ref == WEAPON.none)
    if none then
      u.ammo.set("")
      u.weapon.set("")
    else
      local right = tonumber(value(function() return W.clipAmmoRightDisplay end)) or 0
      local left = tonumber(value(function() return W.clipAmmoLeftDisplay end)) or 0
      local stock = tonumber(value(function() return W.stockAmmoCount end)) or 0
      local mx = tonumber(value(function() return W.clipAmmoMax end)) or 0
      local fed = value(function() return W.ammoFeedFromStock end)
      local clip = right + left
      local low = clip == 0 or (mx > 0 and clip <= math.ceil(mx / 4))
      if fed then u.ammo.set(tostring(clip + stock), low and RED or WHITE)
      else u.ammo.set(tostring(clip) .. " / " .. tostring(stock), low and RED or WHITE) end
      local okN, nm = pcall(function()
        return _DataSources[HX("08a25107b54a1a2f")][HX("4580fab03b7eb9c0")][HX("a55a4e6de0bb623a")][HX("455f116bf695c8f6")]:GetValue(0)
      end)
      u.weapon.set(okN and nm or "")
    end
  end

  -- Kronos HUD theme: picked in the game's HUD option. Kronos swaps BO7's HUD for the element build returns
  -- and closes it when another theme is picked; the update timer is a child of it, so it stops with it.
  local function themeBuild(ctrl, id)
    ctrl = tonumber(ctrl) or 0
    freshBuild()
    local root = LUI.UIElement.new()
    root:SetAnchorsAndPosition(0, 0, 0, 0, 0, 0, 0, 0)
    root.id = id
    pcall(function() root:SetHandleMouse(false) end)
    local step
    S.round = nil
    build(root)
    local u = S.ui
    step = function() if S.ui == u then update() end end
    startLoop(root, ctrl, step, L)
    L("theme built")
    -- 11-29 QoL: zombies-left counter in this theme's look (mods/blackwing_menu/lua/blackwing_qol_post.lua)
    pcall(function() local Q = rawget(_G, "BLACKWING_QOL"); if type(Q) == "table" and type(Q.themeBuilt) == "function" then Q.themeBuilt("t5", root, ctrl) end end)
    return root
  end

  local okT, eT = pcall(function()
    KRONOS.hud.registerTheme({
      id = 990802,
      refHex = "06ace3143d5669cd",
      name = "BLACK OPS 1",
      desc = "Black Ops 1 zombies HUD: red chalk round marks, score bar, ammo count.",
      preview = "bw_hud_t5_preview",
      gumColor = 6881280,
      gumGlow = "uie_t7_core_hud_mapwidget_panelglow",
      build = function(ctrl, id)
        local ok, r = pcall(themeBuild, ctrl, id)
        if not ok then L("build err " .. tostring(r)); error(r, 0) end
        return r
      end,
    })
  end)
  if okT then L("theme registered") else L("theme register err " .. tostring(eT)) end
end
