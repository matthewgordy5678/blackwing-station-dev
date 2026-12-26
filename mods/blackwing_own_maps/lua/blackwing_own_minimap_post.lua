-- Our own maps: BO7 Tactical + Star Wars Holo MINIMAP (v2, 2026-12-25), over BO7's own minimap.
-- Generated from tools/own_map_minimap_template.lua. Pictures bw_own_<map>_mini.png (tools/own_map_mini.py).
-- F10 or Aim + D-pad Down: small -> big -> off. Reads dvar bw_om_pos = "<map> <x> <y> <z> <view yaw> <ms>".
-- Optional dvars: bw_om_size (308), bw_om_x (36), bw_om_y (24), bw_om_rotsign (1), bw_om_zoom, bw_om_zoom_big,
--   bw_om_theme ("auto" | "bo7" | "starwars"). Star Wars maps (Blackwing Station, Mustafar) auto-use Star Wars Holo + BO7 tactical layout.
do
  local G = _G
  local old = rawget(G, "BLACKWING_OWN_MINIMAP")
  if type(old) == "table" and old.alive then
    old.alive = false
    if old.drop then pcall(old.drop) end
  end
  local PACKS = {
    ["zm_factory"] = { title = "THE GIANT", sheets = { { img = "bw_own_zm_factory_mini", px = 1024, x0 = -2652.6, y1 = 1601.6, s = 0.20377, b = { -1932.0, -3327.0, 1652.0, 1505.0 }, lv = "0" } } },
    ["zm_harvest_feast"] = { title = "HARVEST FEAST", sheets = { { img = "bw_own_zm_harvest_feast_mini", px = 1024, x0 = -2447.1, y1 = 3577.1, s = 0.147929, b = { -2314.0, -2444.0, 4342.0, 2676.0 }, lv = "0" } } },
    ["zm_prototype"] = { title = "NACHT DER UNTOTEN", sheets = { { img = "bw_own_zm_prototype_mini", px = 1024, x0 = -765.7, y1 = 1240.7, s = 0.450831, b = { -446.0, -987.0, 1186.0, 1197.0 }, lv = "0" } } },
    ["zm_theater"] = { title = "KINO DER TOTEN", sheets = { { img = "bw_own_zm_theater_mini", px = 2048, x0 = -1901.0, y1 = 2177.0, s = 0.520325, b = { -1781.0, -1527.0, 1915.0, 1945.0 }, lv = "0", zoom = 3.5 } } },
    ["zm_battlefront_outbreak"] = { title = "BLACKWING STATION", sheets = { { img = "bw_own_zm_battlefront_outbreak_mini", px = 2048, x0 = -18711.0, y1 = 22055.0, s = 0.063214, b = { -18088.0, -1624.0, 13064.0, 13336.0 }, lv = "0", zoom = 7 } } },
    ["zm_battlefront_mustafar"] = { title = "MUSTAFAR", sheets = { { img = "bw_own_zm_battlefront_mustafar_mini", px = 1024, x0 = -3262.2, y1 = 4526.2, s = 0.110482, b = { -3084.0, -4396.0, 5828.0, 4180.0 }, lv = "0" } } },
    ["zm_yule_market"] = { title = "YULETIDE OF THE DEAD", sheets = { { img = "bw_own_zm_yule_market_mini", px = 1024, x0 = -2584.9, y1 = 2430.9, s = 0.141794, b = { -2354.0, -4652.0, 4406.0, 2292.0 }, lv = "0" } } },
    ["zm_ttcc_full_map"] = { title = "TOONTOWN", sheets = { { img = "bw_own_zm_ttcc_full_map_mini", px = 1024, x0 = -19904.4, y1 = 20354.4, s = 0.02365, b = { -17751.0, -21719.0, 21241.0, 19129.0 }, lv = "0", zoom = 2, frame = { head = 0x6b3f1d, line = 0xffd34d, text = 0xfff1c2, arrow = 0xe8231a, back = 0xe9d3a0 } } } },
  }
  local THEMES = {
    bo7 = {
      tag = "BO7 TAC",
      bg = 0x070a10,
      header = 0x0b1019,
      border = 0x263244,
      accent = 0xff6a1a,
      bracket = 0xff8a3d,
      title = 0xf2f5fa,
      sub = 0x9aa9be,
      arrow = 0xffe14d,
      dot = 0x38d9ff,
      ring = 0xff6a1a,
      cardinal = 0xb8c7da,
      tint = 0x000000,
      tintA = 0,
    },
    starwars = {
      tag = "SW HOLO",
      bg = 0x040b14,
      header = 0x071524,
      border = 0x154d6e,
      accent = 0x18d8ff,
      bracket = 0xffb830,
      title = 0xdff8ff,
      sub = 0x6fd8f5,
      arrow = 0x18d8ff,
      dot = 0xffb830,
      ring = 0x18d8ff,
      cardinal = 0xffc857,
      tint = 0x0c3c5c,
      tintA = 0.10,
    },
  }
  local M = { alive = true, open = true, big = false, ms = 0, openedMs = 0, everyMs = 80, lastRaw = nil, lastRawMs = 0, sheetKey = nil, themeKey = nil }
  rawset(G, "BLACKWING_OWN_MINIMAP", M)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashAsset = rawget(G, "xhashasset") or rawget(G, "PushXHashAsset") or (type(CL) == "table" and CL.PushXHashAsset)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "own maps minimap: " .. tostring(s)) end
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

  local function inMatch()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    return ok and v == false
  end

  local function getScreen()
    local L = rawget(G, "LUI")
    local getRoot = field(L, "GetRoot")
    if type(getRoot) == "function" then
      local ok, r = pcall(getRoot)
      if ok and r ~= nil then return r end
    end
    local pr = field(L, "primaryRoot")
    if pr ~= nil then return pr end
    local get = field(field(L, "UIRoot"), "GetRootForControllerIndex")
    if type(get) ~= "function" then return nil end
    local ok, e = pcall(get, 0)
    if ok then return e end
    return nil
  end

  local function attached(e)
    if e == nil then return false end
    local ok, p = pcall(function() return e:getParent() end)
    return ok and p ~= nil
  end

  local mats = {}
  local function getMat(name)
    local c = mats[name]
    if c == nil then
      local reg = rawget(G, "RegisterMaterial")
      local ok, m = false, nil
      if type(reg) == "function" then
        ok, m = pcall(reg, hashAsset and hashAsset(name) or name)
      end
      c = (ok and m) or false
      mats[name] = c
    end
    return c or nil
  end

  local function makeFont()
    local fonts = rawget(G, "FONT_HANDLE")
    return field(fonts, "PrimaryBold") or field(fonts, "TertiaryMedium") or field(fonts, "SecondaryRegular")
  end

  local function place(e, l, r, t, b)
    e:SetAnchorsAndPosition(0, 1, 0, 1, math.floor(l), math.floor(r), math.floor(t), math.floor(b))
  end

  local function rect(parent, rgb, a, l, r, t, b)
    local e = LUI.UIImage.new()
    place(e, l, r, t, b)
    e:SetRGB(rgb); e:SetAlpha(a, 0)
    parent:addElement(e)
    return e
  end

  local function label(parent, size, rgb, l, r, t, b, text, align)
    local e = LUI.UIStyledText.new()
    place(e, l, r, t, b)
    local font = makeFont()
    if font then pcall(function() e:SetFont(font) end) end
    pcall(function() e:SetFontSize(size) end)
    pcall(function() e:SetAlignment(align or 0) end)
    e:SetRGB(rgb)
    pcall(function() e:setText(text or "") end)
    parent:addElement(e)
    return e
  end

  local function num(name, def)
    local v = tonumber(getDvar(name, ""))
    if v == nil then return def end
    return v
  end

  local function resolveTheme(mapKey)
    local ov = tostring(getDvar("bw_om_theme", "auto")):lower()
    if THEMES[ov] then return ov, THEMES[ov] end
    if mapKey == "zm_battlefront_outbreak" or mapKey == "zm_battlefront_mustafar" then return "starwars", THEMES.starwars end
    return "bo7", THEMES.bo7
  end

  local DIRS = { "E", "NE", "N", "NW", "W", "SW", "S", "SE" }
  local function compassText(yaw)
    local a = (yaw % 360 + 360) % 360
    local idx = math.floor(((a + 22.5) % 360) / 45) + 1
    return string.format("%s %03d", DIRS[idx] or "N", math.floor(a + 0.5) % 360)
  end

  -- ---------------- panel ----------------
  local function dropPanel()
    if M.panel then pcall(function() M.panel:closeTree() end) end
    M.panel, M.pic, M.dot, M.arrow, M.ring, M.head, M.meta, M.foot, M.note, M.sheetKey, M.themeKey = nil, nil, nil, nil, nil, nil, nil, nil, nil, nil, nil
  end

  local function bwCovered()
    local m = rawget(_G, "BLACKWING_MENU")
    if type(m) ~= "table" or type(m.uiCovered) ~= "function" then return false end
    local ok, v = pcall(m.uiCovered)
    return ok and v == true
  end

  local HEAD = 22
  local FOOT = 0
  local function buildPanel(title, sheet, themeKey, th)
    dropPanel()
    local scr = getScreen()
    if not scr then return end
    local S = M.big and 760 or num("bw_om_size", 308)
    local mx, my = num("bw_om_x", 36), num("bw_om_y", 24)
    local totalH = HEAD + S + FOOT
    local p = LUI.UIElement.new()
    pcall(function() p:SetHandleMouse(false) end)
    pcall(function() p:setPriority(1200) end)
    p:SetAnchorsAndPosition(0, 1, 0, 1, mx, mx + S, my, my + totalH)
    scr:addElement(p)
    local c = sheet and sheet.frame                               -- 12-24: a sheet may bring the colours of its frame (Toontown maps: wood, gold, paper)
    if c then
      local own = {}
      for k, v in pairs(th) do own[k] = v end
      for k, v in pairs({ bg = c.back, border = c.line, header = c.head, accent = c.line, title = c.text, sub = c.text, arrow = c.arrow, bracket = c.line }) do own[k] = v end
      th = own
    end
    M.panel, M.S, M.themeKey = p, S, themeKey

    -- Outer glass backdrop + BO7 tactical border
    rect(p, th.bg, 0.90, -2, S + 2, -2, totalH + 2)
    rect(p, th.border, 0.90, -2, S + 2, -2, 0)
    rect(p, th.border, 0.90, -2, S + 2, totalH, totalH + 2)
    rect(p, th.border, 0.90, -2, 0, 0, totalH)
    rect(p, th.border, 0.90, S, S + 2, 0, totalH)

    -- Header bar: accent tick + map title + live compass/zoom readout
    rect(p, th.header, 0.94, 0, S, 0, HEAD)
    rect(p, th.accent, 1, 0, 4, 3, HEAD - 3)
    rect(p, th.accent, 0.95, 0, S, HEAD - 2, HEAD)
    M.head = label(p, 15, th.title, 10, S - 92, 5, HEAD - 5, title or "MINIMAP", 0)
    M.meta = label(p, 13, th.sub, S - 92, S - 6, 6, HEAD - 5, "N 000", 2)

    -- Map image + subtle holo tint (Star Wars) + cardinal rim markers + player chevron/ring
    if sheet then
      local m = getMat(sheet.img)
      local e = LUI.UIImage.new()
      place(e, 0, S, HEAD, HEAD + S)
      if m then e:setImage(m, 0) else e:SetRGB(th.bg) end
      e:SetAlpha(m and 0.96 or 0.90, 0)
      p:addElement(e)
      M.pic = e

      if th.tintA and th.tintA > 0 then
        rect(p, th.tint, th.tintA, 0, S, HEAD, HEAD + S)
        -- subtle horizontal holo scan bars for Star Wars tactical feel
        for sy = HEAD + 24, HEAD + S - 12, 32 do
          rect(p, th.accent, 0.06, 0, S, sy, sy + 1)
        end
      end

      -- Cardinal N/E/S/W rim markers
      label(p, 12, th.cardinal, S / 2 - 10, S / 2 + 10, HEAD + 2, HEAD + 16, "N", 1)
      label(p, 11, th.sub, S / 2 - 10, S / 2 + 10, HEAD + S - 15, HEAD + S - 1, "S", 1)
      label(p, 11, th.sub, 3, 17, HEAD + S / 2 - 7, HEAD + S / 2 + 7, "W", 0)
      label(p, 11, th.sub, S - 17, S - 3, HEAD + S / 2 - 7, HEAD + S / 2 + 7, "E", 2)

      -- Subtle tactical range ring around player
      local dm = getMat("bw_mm_dot")
      local rg = LUI.UIImage.new()
      place(rg, 0, 26, 0, 26)
      if dm then rg:setImage(dm, 0) end
      rg:SetRGB(th.ring)
      rg:SetAlpha(0.24, 0)
      p:addElement(rg)
      M.ring = rg

      -- Rotating directional chevron
      local am = getMat("bw_mm_arrow")
      local a = LUI.UIImage.new()
      place(a, 0, 34, 0, 34)
      if am then a:setImage(am, 0) end
      a:SetRGB(th.arrow)
      a:SetAlpha(am and 1 or 0, 0)
      p:addElement(a)
      M.arrow = a

      -- Crisp center player pip
      local d = LUI.UIImage.new()
      place(d, 0, 10, 0, 10)
      if dm then d:setImage(dm, 0) end
      d:SetRGB(th.dot)
      d:SetAlpha(1, 0)
      p:addElement(d)
      M.dot = d
    end

    -- 4 BO7 / Star Wars tactical corner brackets
    local B = 14
    rect(p, th.bracket, 0.95, -2, B, -2, 0)
    rect(p, th.bracket, 0.95, -2, 0, -2, B)
    rect(p, th.bracket, 0.95, S - B, S + 2, -2, 0)
    rect(p, th.bracket, 0.95, S, S + 2, -2, B)
    rect(p, th.bracket, 0.95, -2, B, totalH, totalH + 2)
    rect(p, th.bracket, 0.95, -2, 0, totalH - B, totalH + 2)
    rect(p, th.bracket, 0.95, S - B, S + 2, totalH, totalH + 2)
    rect(p, th.bracket, 0.95, S, S + 2, totalH - B, totalH + 2)

    -- Footer micro-bar (only when FOOT > 0)
    if FOOT > 0 then
      rect(p, th.header, 0.92, 0, S, HEAD + S, totalH)
      rect(p, th.border, 0.70, 0, S, HEAD + S, HEAD + S + 1)
      M.foot = label(p, 11, th.sub, 6, S - 6, HEAD + S + 2, totalH - 1, "F10: SIZE  |  " .. th.tag, 0)
    end

    M.note = label(p, 15, 0xffffff, 8, S - 8, HEAD + 18, HEAD + 38, "", 0)
    M.covered = bwCovered()
    if M.covered then p:SetAlpha(0, 0) end
  end

  local function setNote(t)
    if M.note then pcall(function() M.note:setText(t or "") end) end
  end

  local function pickSheet(pack, dx, dy)
    local best, bestArea, near, nearD = nil, nil, nil, nil
    for i, s in ipairs(pack.sheets or {}) do
      local b = s.b
      local area = (b[3] - b[1]) * (b[4] - b[2])
      if dx >= b[1] - 400 and dx <= b[3] + 400 and dy >= b[2] - 400 and dy <= b[4] + 400 then
        if best == nil or area < bestArea then best, bestArea = i, area end
      end
      local ex = math.max(b[1] - dx, 0, dx - b[3])
      local ey = math.max(b[2] - dy, 0, dy - b[4])
      local dd = ex * ex + ey * ey
      if nearD == nil or dd < nearD then near, nearD = i, dd end
    end
    if best then return best, false end
    return near, true
  end

  local function update()
    if not M.open then
      if M.panel then dropPanel() end
      return
    end
    if not inMatch() then return end
    if M.panel and not attached(M.panel) then dropPanel() end
    local raw = getDvar("bw_om_pos", "")
    if raw ~= M.lastRaw then M.lastRaw = raw; M.lastRawMs = M.ms end
    local key, sx, sy, _sz, syaw = string.match(raw, "^(%S+) (%-?%d+) (%-?%d+) (%-?%d+) (%-?%d+)")
    local pack = key and PACKS[key] or nil
    if not pack then M.mine = false; if M.panel then dropPanel() end return end
    if not M.mine then
      M.mine = true
      local o = rawget(G, "BLACKWING_MINIMAP")
      if type(o) == "table" then if o.drop then pcall(o.drop) end o.alive = false end
    end
    local dx, dy, yaw = tonumber(sx), tonumber(sy), tonumber(syaw) or 0
    local si, off = pickSheet(pack, dx, dy)
    M.offMs = off and (M.offMs or M.ms) or nil
    if M.ms - (M.lastRawMs or M.ms) > 3000 or (M.offMs and M.ms - M.offMs > 1500) then
      if M.panel then dropPanel() end
      return
    end
    local sheet = pack.sheets[si]
    local sk = key .. "#" .. si
    local tKey, th = resolveTheme(key)
    if M.sheetKey ~= sk or M.themeKey ~= tKey or not M.panel or not M.pic then
      local t = (pack.title or key)
      if #pack.sheets > 1 then t = t .. " [" .. si .. "/" .. #pack.sheets .. "]" end
      buildPanel(t, sheet, tKey, th)
      M.sheetKey = sk
      M.zu0, M.zv0, M.zw = nil, nil, nil
      log("showing " .. sheet.img .. " (" .. tKey .. ") for " .. key)
    end
    local cov = bwCovered()                                      -- a menu was opened or closed since the panel was made
    if M.panel and cov ~= M.covered then
      M.covered = cov
      pcall(function() M.panel:SetAlpha(cov and 0 or 1, 0) end)
    end
    local S = M.S
    local z = M.big and num("bw_om_zoom_big", 1) or num("bw_om_zoom", sheet.zoom or 1)
    if z < 1 then z = 1 end
    local pu, pv = (dx - sheet.x0) * sheet.s / sheet.px, (sheet.y1 - dy) * sheet.s / sheet.px
    local w = 1 / z
    local u0 = math.max(0, math.min(1 - w, pu - w / 2))
    local v0 = math.max(0, math.min(1 - w, pv - w / 2))
    if M.pic and z > 1 and (M.zu0 ~= u0 or M.zv0 ~= v0 or M.zw ~= w) then
      M.zu0, M.zv0, M.zw = u0, v0, w
      pcall(function() M.pic:SetUMin(u0, 0) end)
      pcall(function() M.pic:SetUMax(u0 + w, 0) end)
      pcall(function() M.pic:SetVMin(v0, 0) end)
      pcall(function() M.pic:SetVMax(v0 + w, 0) end)
    end
    local u = (pu - u0) / w * S
    local v = (pv - v0) / w * S
    u = math.max(6, math.min(S - 6, u))
    v = math.max(6, math.min(S - 6, v))
    local top = HEAD
    if M.ring then
      local rsz = 12 + math.floor(2 * math.sin((M.ms or 0) / 260))
      place(M.ring, u - rsz, u + rsz, top + v - rsz, top + v + rsz)
    end
    if M.dot then place(M.dot, u - 5, u + 5, top + v - 5, top + v + 5) end
    if M.arrow then
      place(M.arrow, u - 17, u + 17, top + v - 17, top + v + 17)
      pcall(function() M.arrow:SetZRotation(yaw * num("bw_om_rotsign", 1), 0) end)
    end
    if M.meta then
      local ztag = z > 1.05 and string.format("%.1fx", z) or "FULL"
      pcall(function() M.meta:setText(compassText(yaw) .. " " .. ztag) end)
    end
    if off then setNote("OUTSIDE MAP") else setNote("") end
  end

  local function toggle(why)
    if not M.open then M.open, M.big = true, false elseif not M.big then M.big = true else M.open = false end
    dropPanel()
    if M.open then pcall(update) end
    log((M.open and (M.big and "big" or "small") or "off") .. " (" .. tostring(why) .. ")")
  end
  M.toggle = toggle

  local function startTimer()
    if not M.alive then return end
    if M.timer then
      if attached(M.timer) then return end
      pcall(function() M.timer:closeTree() end)
      M.timer = nil
    end
    local scr = getScreen()
    if not scr then return end
    pcall(function()
      local t = LUI.UIElement.new()
      pcall(function() t:SetHandleMouse(false) end)
      scr:addElement(t)
      M.timer = t
      local function loop()
        if not M.alive or M.timer ~= t then return end
        M.ms = M.ms + M.everyMs
        local ok, err = pcall(update)
        if not ok and M.lastErr ~= tostring(err) then M.lastErr = tostring(err); log("update error: " .. M.lastErr) end
        local okw, anim = pcall(function() return t:Wait(M.everyMs) end)
        if okw and anim then anim.onComplete = loop else M.timer = nil end
      end
      loop()
    end)
  end

  local installed = setmetatable({}, { __mode = "k" })
  local function hookInput()
    local api = field(rawget(G, "LUI"), "UIRoot")
    local orig = field(api, "QueueInput")
    if type(orig) ~= "function" or installed[api] then return end
    local wrap = function(root, c, rootName, down, button, bind, qualifier, x, y, reset, k, uiBind, ...)
      local eat = false
      pcall(function()
        if not M.alive or (tonumber(c) or 0) ~= 0 then return end
        local kn = tostring(k or ""):lower():gsub("^key_", "")
        local bn = tostring(button or ""):lower():gsub("^button_", "")
        local bd = (tostring(bind or "") .. " " .. tostring(uiBind or "")):lower()
        if bn == "ltrig" or bn == "lt" or bn == "left_trigger" or bd:find("speed_throw", 1, true) or bd:find("+ads", 1, true) then
          if down == true then M.ads = true elseif down == false then M.ads = false end
        end
        if M.mine ~= true then return end
        if kn == "f10" or bn == "f10" then
          eat = true
          if down == true and inMatch() then toggle("F10") end
        elseif M.ads == true and (bn == "down" or bn == "dpad_down") and down == true and inMatch() then
          toggle("Aim + D-pad Down")
        end
      end)
      if eat then return true end
      return orig(root, c, rootName, down, button, bind, qualifier, x, y, reset, k, uiBind, ...)
    end
    installed[api] = true
    pcall(function() api.QueueInput = wrap end)
    if field(api, "QueueInput") ~= wrap and type(hashName) == "function" then
      pcall(function() api[hashName("QueueInput")] = wrap end)
    end
    log("input hook installed (F10 / Aim + D-pad Down)")
  end

  M.drop = function()
    dropPanel()
    if M.timer then pcall(function() M.timer:closeTree() end) end
    M.timer = nil
  end

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    K.onRequire(function() if M.alive then pcall(startTimer); pcall(hookInput) end end)
  end
  pcall(startTimer)
  pcall(hookInput)
  log("loaded v2 (BO7 Tactical + Star Wars Holo; F10 / Aim + D-pad Down)")
end
