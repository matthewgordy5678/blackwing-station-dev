-- Blackwing Station: MAIN-MENU TAKEOVER for BO7 (like the BO3 mod's frontend). At BO7's main menu (Engine.InFrontend)
-- a full-screen Blackwing page covers BO7's menu: banner, PLAY / HEROES / MODES / PERKS / RELICS / BOTS.
-- Esc (or the "BO7 MENU" button) hides it to reach BO7's own menu; F6, LT + D-pad Right, or the top "BLACKWING STATION"
-- button brings it back. It takes over again every time you return to the frontend. PLAY hides it for BO7's Zombies
-- Select Match; HEROES opens blackwing_operators_post.lua; the others open the F7 menu on that tab. No audio.
-- Locals only (no new globals); every hook is pcall-guarded and hooked once.
do
  local G = _G
  local old = rawget(G, "BLACKWING_FRONTEND")
  if type(old) == "table" and old.alive then
    old.alive = false
    if old.drop then pcall(old.drop) end
  end
  local F = { alive = true, wanted = false, sel = 1, hits = {}, cornerHits = {}, tileEls = {} }
  rawset(G, "BLACKWING_FRONTEND", F)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing frontend: " .. tostring(s)) end
  end

  local function field(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok and v ~= nil then return v end
    if type(hashName) == "function" then
      ok, v = pcall(function() return t[hashName(k)] end)
      if ok then return v end
    end
    return nil
  end

  local function dvarKey(name)
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then return h end
    end
    return name
  end

  local function getDvar(name, def)
    local f = field(rawget(G, "Dvar"), "GetDvarString") or field(rawget(G, "Dvar"), "0x254084d7ca2317bb")
    if type(f) == "function" then
      local ok, v = pcall(f, dvarKey(name))
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    end
    return def
  end

  local function setDvar(name, val)
    local s = tostring(val)
    local f = field(rawget(G, "Dvar"), "SetDvarString")
    if type(f) == "function" then pcall(f, dvarKey(name), s) end
    local exec = field(rawget(G, "Engine"), "ExecNow") or field(rawget(G, "Engine"), "0xeb81a5136c5503e4")
    if type(exec) == "function" then pcall(exec, "set " .. name .. " \"" .. s .. "\"", 0) end
  end

  local function inFrontend()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return true end
    local ok, v = pcall(f)
    return not (ok and v == false)
  end

  local function getScreen()
    local getRoot = field(LUI, "GetRoot")
    if type(getRoot) == "function" then
      local ok, r = pcall(getRoot)
      if ok and r ~= nil then return r end
    end
    local pr = field(LUI, "primaryRoot")
    if pr ~= nil then return pr end
    local get = field(field(LUI, "UIRoot"), "GetRootForControllerIndex")
    if type(get) ~= "function" then return nil end
    local ok, e = pcall(get, 0)
    if not ok or e == nil then return nil end
    for _ = 1, 16 do
      local okp, up = pcall(function() return e:getParent() end)
      if not okp or up == nil or up == e then break end
      e = up
    end
    return e
  end

  -- 11-29 WHITE IMAGES fix: this page is built at file load, BEFORE Kronos loads mod images (poi_reg.log: "images:
  -- 1573 loaded" and the per-image "texture" lines come after "blackwing frontend: loaded"). A material asked for then
  -- comes back as BO7's plain white one, and the old cache kept that forever. Cache entries now expire after 2 s
  -- (8 timer ticks) and refresh() puts the banner back on, so the real picture appears once Kronos has it.
  local mats = {}
  local function getMat(name)
    if not name or name == "" then return nil end
    local c = mats[name]
    local tick = F.tick or 0
    if c == nil or tick - c.at >= 8 then
      local ok, m = pcall(function() return RegisterMaterial(hashAsset and hashAsset(name) or name) end)
      c = { m = (ok and m) or false, at = tick }
      mats[name] = c
    end
    return c.m or nil
  end

  local function makeFont()
    local fonts = rawget(G, "FONT_HANDLE")
    return field(fonts, "PrimaryBold") or field(fonts, "TertiaryMedium") or field(fonts, "SecondaryRegular")
  end

  local function rect(parent, rgb, a, l, r, t, b)
    local e = LUI.UIImage.new()
    e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b)
    e:SetRGB(rgb); e:SetAlpha(a, 0)
    parent:addElement(e)
    return e
  end

  local function image(parent, l, r, t, b)
    local e = LUI.UIImage.new()
    e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b)
    e:SetAlpha(0, 0)
    parent:addElement(e)
    return e
  end

  local function label(parent, font, size, rgb, l, r, t, b, text)
    local e = LUI.UIStyledText.new()
    e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b)
    if font then pcall(function() e:SetFont(font) end) end
    pcall(function() e:SetFontSize(size) end)
    pcall(function() e:SetAlignment(0) end)
    e:SetRGB(rgb)
    pcall(function() e:setText(text or "") end)
    parent:addElement(e)
    return e
  end

  local function setText(e, s) if e then pcall(function() e:setText(s or "") end) end end
  local function setAlpha(e, a) if e then pcall(function() e:SetAlpha(a, 0) end) end end

  local function heroAt(idx)
    local list = rawget(G, "BLACKWING_ALL_HEROES")
    local h = type(list) == "table" and list[(tonumber(idx) or 0) + 1]
    if type(h) == "table" then return h end
    return { idx = 0, name = "RANDOM", img = "", perk = "random hero perk", desc = "" }
  end

  -- F7 tab indices in blackwing_menu_post.lua TABS: PLAY 1, HEROES 2, MODES 3, PERKS 4, WEAPONS 5, SANDBOX 6, BOTS 7, RELICS 8
  local function openF7(tab)
    local M = rawget(G, "BLACKWING_MENU")
    if type(M) ~= "table" or not M.alive then F.status = "F7 menu not loaded"; return end
    M.open = false; M.tab = tab; M.sel = 1; M.scroll = 0; M.dirty = true
    -- M.wrap is the F7 menu's own QueueInput wrapper: a synthetic F7 press opens it the normal way (pushAll + refreshUI).
    if type(M.wrap) == "function" then pcall(M.wrap, nil, 0, nil, true, "", "", "", 0, 0, false, "f7", "") end
    if not M.open and type(M.openFromTile) == "function" then pcall(M.openFromTile) end
    M.tab = tab
  end

  local function opsOpen()
    local O = rawget(G, "BLACKWING_OPERATORS")
    return type(O) == "table" and O.alive and O.open
  end
  local function f7Open()
    local M = rawget(G, "BLACKWING_MENU")
    return type(M) == "table" and M.alive and (M.open or M.fizzOpen)
  end

  local TILES = {
    { name = "PLAY", desc = "BO7 Zombies - Select Match", fn = function()
      F.wanted = false
      F.status = "Pick Zombies > Select Match (F6 brings Blackwing back)"
    end },
    { name = "HEROES", desc = "Our heroes by era + BO7 operators", fn = function()
      local O = rawget(G, "BLACKWING_OPERATORS")
      if type(O) == "table" and O.alive and O.openMenu then O.openMenu() else openF7(2) end
    end },
    { name = "MODES", desc = "Gun Game, XP, match rules", fn = function() openF7(3) end },
    { name = "PERKS", desc = "All 215 Blackwing perks", fn = function() openF7(4) end },
    { name = "RELICS", desc = "Cursed relics for bonus XP", fn = function() openF7(8) end },
    { name = "BOTS", desc = "Squadmates / computer players", fn = function() openF7(7) end },
  }

  local refresh
  local function hit(l, r, t, b, fn) F.hits[#F.hits + 1] = { l = l, r = r, t = t, b = b, fn = fn } end

  local function drop()
    if F.panel then pcall(function() F.panel:closeTree() end) end
    if F.corner then pcall(function() F.corner:closeTree() end) end
    F.panel, F.corner, F.root, F.tileEls, F.hits, F.cornerHits = nil, nil, nil, {}, {}, {}
  end
  F.drop = function() drop(); if F.timer then pcall(function() F.timer:closeTree() end); F.timer = nil end end

  local function build(scr)
    drop()
    local font = makeFont()
    -- small "bring it back" button shown while the page is hidden
    local c = LUI.UIElement.new()
    c:SetAnchorsAndPosition(0, 1, 0, 1, 0, 1920, 0, 1080)
    pcall(function() c:setPriority(1100) end)
    scr:addElement(c)
    rect(c, 0x141d30, 0.96, 760, 1160, 8, 46)
    rect(c, 0xf1913e, 1, 760, 764, 8, 46)
    label(c, font, 20, 0xffd798, 776, 1156, 16, 40, "BLACKWING STATION  [F6]")
    F.cornerHits = { { l = 760, r = 1160, t = 8, b = 46, fn = function() F.wanted = true end } }
    F.corner = c

    local p = LUI.UIElement.new()
    p:SetAnchorsAndPosition(0, 1, 0, 1, 0, 1920, 0, 1080)
    pcall(function() p:SetHandleMouse(true) end)
    pcall(function() p:setPriority(1250) end)
    scr:addElement(p)
    F.panel, F.root = p, scr
    rect(p, 0x05080f, 0.97, 0, 1920, 0, 1080)
    local ban = image(p, 460, 1460, 30, 300)
    local bm = getMat("bw_frontend_banner")   -- 11-29: blackwing_menu_banner drew as a white box in the owner's test
    if bm then pcall(function() ban:setImage(bm, 0); ban:SetAlpha(1, 0) end) end
    F.ban = ban
    label(p, font, 60, 0xffd798, 90, 1830, 310, 376, "BLACKWING STATION")
    label(p, font, 22, 0x9fb3c8, 92, 1830, 380, 408, "OUTBREAK  //  BO7 ZOMBIES")
    rect(p, 0xff7628, 1, 90, 1842, 412, 415)
    local tw, tg = 280, 12
    for i, t in ipairs(TILES) do
      local l = 90 + (i - 1) * (tw + tg)
      local e = {}
      e.bg = rect(p, 0x141d30, 0.9, l, l + tw, 440, 700)
      e.bar = rect(p, 0xff7628, 1, l, l + tw, 440, 446)
      label(p, font, 40, 0xffffff, l + 20, l + tw - 10, 560, 606, t.name)
      label(p, font, 18, 0x9fb3c8, l + 20, l + tw - 10, 616, 680, t.desc)
      F.tileEls[i] = e
      hit(l, l + tw, 440, 700, function() F.sel = i; t.fn() end)
    end
    -- current hero card
    rect(p, 0x0d1421, 0.95, 90, 960, 740, 930)
    F.heroImg = image(p, 100, 270, 750, 920)
    F.heroName = label(p, font, 30, 0xffd798, 290, 950, 760, 800, "")
    F.heroPerk = label(p, font, 20, 0xff7628, 290, 950, 808, 834, "")
    F.heroDesc = label(p, font, 17, 0xffffff, 290, 950, 842, 900, "")
    hit(90, 960, 740, 930, function() TILES[2].fn() end)
    -- BO7 MENU button
    rect(p, 0x141d30, 0.96, 1440, 1842, 960, 1024)
    rect(p, 0xf1913e, 1, 1440, 1444, 960, 1024)
    label(p, font, 26, 0xffd798, 1460, 1838, 978, 1008, "BO7 MENU  [ESC]")
    hit(1440, 1842, 960, 1024, function() F.wanted = false end)
    F.statusTxt = label(p, font, 20, 0x7ee787, 90, 1420, 960, 988, "")
    label(p, font, 16, 0x9fb3c8, 90, 1420, 1000, 1024, "Left/Right or click: choose   Enter/A: open   Esc/B: BO7 menu   F6 or LT + D-pad Right: back to Blackwing")
  end

  local function visible() return F.wanted and not f7Open() and not opsOpen() end

  refresh = function()
    if not inFrontend() then drop(); return end
    local scr = getScreen()
    if not scr then return end
    if not F.panel or F.root ~= scr then
      local ok, err = pcall(build, scr)
      if not ok then log("build error: " .. tostring(err)); drop(); return end
    end
    local vis = visible()
    setAlpha(F.panel, vis and 1 or 0)
    setAlpha(F.corner, (not vis and not f7Open() and not opsOpen()) and 1 or 0)
    if not vis then return end
    F.tick = (F.tick or 0) + 1
    if F.ban and F.tick % 8 == 0 then   -- re-apply: the first one may be BO7's white stand-in (see getMat)
      local bm = getMat("bw_frontend_banner")
      if bm then pcall(function() F.ban:setImage(bm, 0); F.ban:SetAlpha(1, 0) end) end
    end
    for i, e in ipairs(F.tileEls) do
      local s = i == F.sel
      pcall(function() e.bg:SetRGB(s and 0x8a3a10 or 0x141d30) end)
      setAlpha(e.bg, s and 0.98 or 0.9)
      setAlpha(e.bar, s and 1 or 0.35)
    end
    local opSel = tonumber(getDvar("bw_op_skin", ""))
    local h = heroAt(getDvar("bw_hero", "0"))
    local m = nil
    if opSel then m = getMat("bw_op_tile") elseif h.img and h.img ~= "" then m = getMat(h.img) end   -- RANDOM has no portrait: hide it
    if m then pcall(function() F.heroImg:setImage(m, 0) end); setAlpha(F.heroImg, 1) else setAlpha(F.heroImg, 0) end
    setText(F.heroName, opSel and ("BO7 OPERATOR " .. opSel) or ("HERO: " .. tostring(h.name)))
    setText(F.heroPerk, opSel and "STOCK BO7 OPERATOR" or ("SIGNATURE PERK: " .. string.upper(tostring(h.perk or ""))))
    setText(F.heroDesc, opSel and "no hero perk" or tostring(h.desc or ""))
    setText(F.statusTxt, F.status or "")
  end

  local function hookInput()
    if F.inHooked then return end
    local api = field(LUI, "UIRoot")
    local orig = field(api, "QueueInput")
    if type(orig) ~= "function" then return end
    local wrap = function(...)
      local _, c, _, down, button, bind, _, _, _, _, k, uiBind = ...
      if F.alive and (tonumber(c) or 0) == 0 and inFrontend() and not f7Open() and not opsOpen() then
        local kn = tostring(k or ""):lower():gsub("^key_", "")
        local bn = tostring(button or ""):lower():gsub("^button_", "")
        local bd = (tostring(bind or "") .. " " .. tostring(uiBind or "")):lower()
        if bn == "ltrig" or bn == "lt" or bn == "left_trigger" or bd:find("speed_throw", 1, true) or bd:find("+ads", 1, true) then
          if down == true then F.adsHeld = true elseif down == false then F.adsHeld = false end
        end
        local O = rawget(G, "BLACKWING_OPERATORS")
        local opsScreen = type(O) == "table" and O.alive and O.opsMenu ~= nil
        if (kn == "f6" and not opsScreen) or (F.adsHeld and (bn == "right" or bn == "dpad_right") and not F.wanted) then
          if down == true then F.wanted = not F.wanted; F.status = nil; pcall(refresh) end
          return true
        end
        if F.wanted and kn ~= "f7" and bn ~= "f7" then
          if down == true then
            if kn == "escape" or kn == "backspace" or bn == "secondary" or bn == "b" then
              F.wanted = false
            elseif kn == "leftarrow" or kn == "left" or kn == "a" or kn == "q" or bn == "left" or bn == "dpad_left" or bn == "shoulderl" then
              F.sel = ((F.sel - 2) % #TILES) + 1
            elseif kn == "rightarrow" or kn == "right" or kn == "d" or kn == "e" or bn == "right" or bn == "dpad_right" or bn == "shoulderr" then
              F.sel = (F.sel % #TILES) + 1
            elseif kn == "enter" or kn == "return" or kn == "kp_enter" or kn == "space" or bn == "primary" then
              pcall(TILES[F.sel].fn)
            end
            pcall(refresh)
          end
          return true
        end
      end
      return orig(...)
    end
    pcall(function() api.QueueInput = wrap end)
    if field(api, "QueueInput") ~= wrap and type(hashName) == "function" then
      pcall(function() api[hashName("QueueInput")] = wrap end)
    end
    F.inHooked = true
    log("input hook installed verified=" .. tostring(field(api, "QueueInput") == wrap))
  end

  local function toUnits(rootArg, mx, my)
    local r = rootArg or getScreen()
    local rpu = r and field(r, "RootPixelsToUnits")
    if type(rpu) == "function" then
      local ok, ux, uy = pcall(rpu, r, mx, my)
      if ok and type(ux) == "number" and type(uy) == "number" and ux >= 0 and uy >= 0 then return ux, uy end
    end
    local gw, gh = r and field(r, "getWidth"), r and field(r, "getHeight")
    if type(gw) == "function" and type(gh) == "function" then
      local okW, rw = pcall(gw, r)
      local okH, rh = pcall(gh, r)
      if okW and okH and type(rw) == "number" and type(rh) == "number" and rw > 640 and rh > 480 then
        return mx * 1920 / rw, my * 1080 / rh
      end
    end
    return mx, my
  end

  local function hookMouse()
    if F.mouseHooked then return end
    local api = field(LUI, "UIRoot")
    local orig = field(api, "QueueMouseInput")
    if type(orig) ~= "function" then return end
    local wrap = function(...)
      if F.alive and F.panel and inFrontend() and not f7Open() and not opsOpen() then
        local n = select("#", ...)
        local down, nums = nil, {}
        for i = 2, n do
          local v = select(i, ...)
          if type(v) == "boolean" and down == nil then down = v
          elseif type(v) == "number" then nums[#nums + 1] = v end
        end
        local mx, my
        if #nums >= 2 then mx, my = toUnits(select(1, ...), nums[#nums - 1], nums[#nums]) end
        if F.wanted then
          if down == true and mx then
            for i = #F.hits, 1, -1 do
              local h = F.hits[i]
              if mx >= h.l and mx <= h.r and my >= h.t and my <= h.b then pcall(h.fn); break end
            end
            pcall(refresh)
          end
          return true
        elseif down == true and mx then
          for _, h in ipairs(F.cornerHits or {}) do
            if mx >= h.l and mx <= h.r and my >= h.t and my <= h.b then pcall(h.fn); pcall(refresh); return true end
          end
        end
      end
      local ok, res = pcall(orig, ...)
      if ok and type(res) == "boolean" then return res end
      return false
    end
    pcall(function() api.QueueMouseInput = wrap end)
    if field(api, "QueueMouseInput") ~= wrap and type(hashName) == "function" then
      pcall(function() api[hashName("QueueMouseInput")] = wrap end)
    end
    F.mouseHooked = true
  end

  local function startTimer()
    if not F.alive or F.timer then return end
    local scr = getScreen()
    if not scr then return end
    pcall(function()
      local t = LUI.UIElement.new()
      pcall(function() t:SetHandleMouse(false) end)
      scr:addElement(t)
      F.timer = t
      local function loop()
        if not F.alive or F.timer ~= t then return end
        pcall(hookInput); pcall(hookMouse)
        local fe = inFrontend()
        -- 11-29: no longer pops up on its own (owner: menu lives inside BO7's pages).
        -- Opens with F6 / the top "Blackwing Station" button; set bw_fe_auto 1 for the old auto takeover.
        if fe and not F.wasFe and getDvar("bw_fe_auto", "0") == "1" then F.wanted = true end
        F.wasFe = fe
        pcall(refresh)
        local okw, anim = pcall(function() return t:Wait(250) end)
        if okw and anim then anim.onComplete = loop else F.timer = nil end
      end
      loop()
    end)
  end

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    K.onRequire(function()
      if F.alive then pcall(hookInput); pcall(hookMouse); pcall(startTimer) end
    end)
  end
  pcall(hookInput); pcall(hookMouse); pcall(startTimer)
  log("loaded (Blackwing Station main-menu takeover; Esc = BO7 menu, F6 = back)")
end
