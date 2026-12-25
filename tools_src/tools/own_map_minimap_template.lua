-- Our own maps: the MINIMAP, over BO7's own one (that shows the BO7 map far below us). Made by tools/bo3_own_map.py out of
-- tools/own_map_minimap_template.lua. Pictures bw_own_<map>_mini.png (tools/own_map_mini.py). It opens by itself on our maps.
-- F10 or Aim + D-pad Down: small, big, off. The script writes dvar bw_om_pos = "<map> <x> <y> <z> <view yaw> <ms>" (the map's own places).
-- Optional dvars: bw_om_size (300), bw_om_x / bw_om_y (gap from the top-left corner, 36 / 24), bw_om_rotsign,
-- bw_om_zoom / bw_om_zoom_big (KINO-MINIMAP-384: 1 = whole sheet; a pack sheet may carry zoom = <n> as its small-panel default).
do
  local G = _G
  local old = rawget(G, "BLACKWING_OWN_MINIMAP")
  if type(old) == "table" and old.alive then
    old.alive = false
    if old.drop then pcall(old.drop) end
  end
  local PACKS = {
    --PACKS
  }
  local M = { alive = true, open = true, big = false, ms = 0, openedMs = 0, everyMs = 200, lastRaw = nil, lastRawMs = 0, sheetKey = nil }
  rawset(G, "BLACKWING_OWN_MINIMAP", M)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)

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

  local function label(parent, size, rgb, l, r, t, b, text)
    local e = LUI.UIStyledText.new()
    place(e, l, r, t, b)
    local font = makeFont()
    if font then pcall(function() e:SetFont(font) end) end
    pcall(function() e:SetFontSize(size) end)
    pcall(function() e:SetAlignment(0) end)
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

  -- ---------------- panel ----------------
  local function dropPanel()
    if M.panel then pcall(function() M.panel:closeTree() end) end
    M.panel, M.pic, M.dot, M.arrow, M.head, M.note, M.sheetKey = nil, nil, nil, nil, nil, nil, nil
  end

  local HEAD = 26
  local function buildPanel(title, sheet)
    dropPanel()
    local scr = getScreen()
    if not scr then return end
    local S = M.big and 760 or num("bw_om_size", 300)
    local mx, my = num("bw_om_x", 36), num("bw_om_y", 24)
    local p = LUI.UIElement.new()
    pcall(function() p:SetHandleMouse(false) end)
    pcall(function() p:setPriority(1200) end)
    p:SetAnchorsAndPosition(0, 1, 0, 1, mx, mx + S, my, my + S + HEAD)
    scr:addElement(p)
    M.panel, M.S = p, S
    local c = sheet and sheet.frame or {}                         -- 12-24: a sheet may bring the colours of its frame (Toontown maps: wood, gold, paper)
    if c.back then                                               -- and a rim all round, like a picture on the wall
      rect(p, c.head, 1, -7, S + 7, -5, S + HEAD + 7)
      rect(p, c.line, 1, -4, S + 4, -2, S + HEAD + 4)
      rect(p, c.back, 1, -2, S + 2, 0, S + HEAD + 2)
    end
    rect(p, c.head or 0x0a0e18, c.head and 1 or 0.85, 0, S, 0, HEAD)
    rect(p, c.line or 0xe8611a, 1, 0, S, HEAD - 3, HEAD)
    M.head = label(p, 16, c.text or 0xffd798, 8, S - 8, 4, HEAD - 4, title or "MINIMAP")
    if sheet then
      local m = getMat(sheet.img)
      local e = LUI.UIImage.new()
      place(e, 0, S, HEAD, HEAD + S)
      if m then e:setImage(m, 0) else e:SetRGB(0x0a0e18) end
      e:SetAlpha(m and 1 or 0.9, 0)
      p:addElement(e)
      M.pic = e
      local am = getMat("bw_mm_arrow")
      local a = LUI.UIImage.new()
      place(a, 0, 34, 0, 34)
      if am then a:setImage(am, 0) end
      a:SetRGB(c.arrow or 0xffe14d)
      a:SetAlpha(am and 1 or 0, 0)
      p:addElement(a)
      M.arrow = a
      local dm = getMat("bw_mm_dot")
      local d = LUI.UIImage.new()
      place(d, 0, 14, 0, 14)
      if dm then d:setImage(dm, 0) end
      d:SetRGB(0xff3b30)
      d:SetAlpha(1, 0)
      p:addElement(d)
      M.dot = d
    end
    M.note = label(p, 16, 0xffffff, 8, S - 8, HEAD + 6, HEAD + 26, "")
  end

  local function setNote(t)
    if M.note then pcall(function() M.note:setText(t or "") end) end
  end

  -- sheet under the player (padded 400), smallest first; else the nearest one ("off the map")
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
    if not pack then M.mine = false; if M.panel then dropPanel() end return end        -- not one of our maps: BO7's own minimap stays
    if not M.mine then
      M.mine = true
      local o = rawget(G, "BLACKWING_MINIMAP")                                           -- the older minimap (imported maps) has nothing to show here
      if type(o) == "table" then if o.drop then pcall(o.drop) end o.alive = false end
    end
    local dx, dy, yaw = tonumber(sx), tonumber(sy), tonumber(syaw) or 0
    local si, off = pickSheet(pack, dx, dy)
    -- 12-22: the ELIMINATED screen still showed it. The script sends the place 4 times a second while the match runs and stops at the end;
    -- somebody who is out and looks on is nowhere on the sheet
    M.offMs = off and (M.offMs or M.ms) or nil
    if M.ms - (M.lastRawMs or M.ms) > 3000 or (M.offMs and M.ms - M.offMs > 1500) then
      if M.panel then dropPanel() end
      return
    end
    local sheet = pack.sheets[si]
    local sk = key .. "#" .. si
    if M.sheetKey ~= sk or not M.panel or not M.pic then
      local t = (pack.title or key)
      if #pack.sheets > 1 then t = t .. "  [" .. si .. "/" .. #pack.sheets .. "  L" .. (sheet.lv or "") .. "]" end
      buildPanel(t, sheet)
      M.sheetKey = sk
      M.zu0, M.zv0, M.zw = nil, nil, nil
      log("showing " .. sheet.img .. " for " .. key .. " (player " .. sx .. " " .. sy .. ")")
    end
    local S = M.S
    -- KINO-MINIMAP-384: zoom. Small panel = a window of 1/zoom of the sheet around the player (UV crop, SetUMin/SetUMax/SetVMin/SetVMax
    -- as rex_arena / blackwater_lake use them), big panel = the whole sheet. Dvars bw_om_zoom (small, default sheet.zoom or 1) and
    -- bw_om_zoom_big (default 1). The window stops at the sheet edges, then the arrow moves off-centre.
    local z = M.big and num("bw_om_zoom_big", 1) or num("bw_om_zoom", sheet.zoom or 1)
    if z < 1 then z = 1 end
    local pu, pv = (dx - sheet.x0) * sheet.s / sheet.px, (sheet.y1 - dy) * sheet.s / sheet.px   -- 0..1 on the sheet
    local w = 1 / z
    local u0 = math.max(0, math.min(1 - w, pu - w / 2))
    local v0 = math.max(0, math.min(1 - w, pv - w / 2))
    if M.pic and z > 1 and (M.zu0 ~= u0 or M.zv0 ~= v0 or M.zw ~= w) then   -- z 1: no UV call (a fresh panel shows the whole sheet)
      M.zu0, M.zv0, M.zw = u0, v0, w
      pcall(function() M.pic:SetUMin(u0, 0) end)
      pcall(function() M.pic:SetUMax(u0 + w, 0) end)
      pcall(function() M.pic:SetVMin(v0, 0) end)
      pcall(function() M.pic:SetVMax(v0 + w, 0) end)
    end
    local u = (pu - u0) / w * S
    local v = (pv - v0) / w * S
    u = math.max(4, math.min(S - 4, u))
    v = math.max(4, math.min(S - 4, v))
    local top = HEAD
    if M.dot then place(M.dot, u - 7, u + 7, top + v - 7, top + v + 7) end
    if M.arrow then
      place(M.arrow, u - 17, u + 17, top + v - 17, top + v + 17)
      pcall(function() M.arrow:SetZRotation(yaw * num("bw_om_rotsign", 1), 0) end)
    end
    if off then setNote("outside the map")
        else setNote("") end
  end

  local function toggle(why)
    if not M.open then M.open, M.big = true, false elseif not M.big then M.big = true else M.open = false end
    dropPanel()
    if M.open then pcall(update) end
    log((M.open and (M.big and "big" or "small") or "off") .. " (" .. tostring(why) .. ")")
  end
  M.toggle = toggle

  -- ---------------- timer ----------------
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

  -- ---------------- input: F10 / Aim + D-pad Down ----------------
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
          toggle("Aim + D-pad Down")   -- not eaten: BO7 still gets the D-pad press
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
  log("loaded (F10 / Aim + D-pad Down in a match; position from dvar bw_om_pos)")
end
