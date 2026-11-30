-- Blackwing Station: Outbreak - MATCH RULES page (the BO3 menu's rules, BO7 Kronos).
-- F5 (keyboard) or Aim + D-pad Up (controller) opens / closes. Up/Down selects, Left/Right/Enter changes, Esc closes.
-- 11-29: controller combo moved from Aim + D-pad Right (that one also opens the F9 Blackwing Pass page and, in the
-- front end, the F6 page: only one of them got the press, depending on load order). Aim + D-pad Left = F7 menu.
-- Each row sets dvar bw_rule_<name> (0 = stock); mods/blackwing_menu/scripts/zm_blackwing_rules.gsc reads them.
-- Locals only (no new globals). A reload bumps dvar bw_rules_lua_gen so an older copy's hook goes quiet.
do
  local G = _G
  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then
      pcall(K.log, "blackwing rules: " .. tostring(s))
    end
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

  local function getDvar(name, def)
    local D = rawget(G, "Dvar")
    local key = name
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then key = h end
    end
    local f = field(D, "GetDvarString") or field(D, "0x254084d7ca2317bb")
    if type(f) == "function" then
      local ok, v = pcall(f, key)
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    end
    return def
  end

  local function setDvar(name, val)
    local s = tostring(val)
    local D = rawget(G, "Dvar")
    local key = name
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then key = h end
    end
    local f = field(D, "SetDvarString")
    if type(f) == "function" then pcall(f, key, s) end
    if getDvar(name, nil) ~= s then
      local eng = rawget(G, "Engine")
      local exec = field(eng, "ExecNow") or field(eng, "0xeb81a5136c5503e4")
      if type(exec) == "function" then
        pcall(exec, "set " .. name .. " \"" .. s .. "\"", 0)
      end
    end
  end

  local function inMatch()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    return ok and v == false
  end

  local function getScreen()
    local getRoot = field(LUI, "GetRoot")
    if type(getRoot) == "function" then
      local ok, r = pcall(getRoot)
      if ok and r ~= nil then return r end
    end
    return field(LUI, "primaryRoot")
  end

  local function getMat(name)
    local ok, m = pcall(function()
      return RegisterMaterial(hashAsset and hashAsset(name) or name)
    end)
    if ok then return m end
    return nil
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

  local function label(parent, font, size, rgb, align, l, r, t, b, text)
    local e = LUI.UIStyledText.new()
    e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b)
    if font then pcall(function() e:SetFont(font) end) end
    pcall(function() e:SetFontSize(size) end)
    pcall(function() e:SetAlignment(align) end)
    e:SetRGB(rgb)
    pcall(function() e:setText(text or "") end)
    parent:addElement(e)
    return e
  end

  -- generation guard (no globals): the newest loaded copy owns the page
  local myGen = (tonumber(getDvar("bw_rules_lua_gen", "0")) or 0) + 1
  setDvar("bw_rules_lua_gen", tostring(myGen))
  local function alive()
    return (tonumber(getDvar("bw_rules_lua_gen", "0")) or 0) == myGen
  end

  -- The rows (same list as C:\BO7 Kronos\blackwing_rules_rows.md). First value = stock.
  local ROWS = {
    { name = "ZOMBIE SPEED", dvar = "bw_rule_zspeed",
      desc = "How every zombie moves. NORMAL = the game's own (faster each round). Changes zombies already up too.",
      opts = { { "NORMAL", "0" }, { "WALKERS", "1" }, { "RUNNERS", "2" }, { "SPRINTERS", "3" }, { "SUPER SPRINTERS", "4" } } },
    { name = "HEADSHOTS ONLY", dvar = "bw_rule_headshots",
      desc = "Bullets only hurt a zombie in the head; melee, explosives and wonder weapons still count.",
      opts = { { "OFF", "0" }, { "ON", "1" } } },
    { name = "HARDCORE", dvar = "bw_rule_hardcore",
      desc = "Every player has 100 health at most and health never comes back by itself.",
      opts = { { "OFF", "0" }, { "ON", "1" } } },
    { name = "VAMPIRE", dvar = "bw_rule_vampire",
      desc = "Your health drains 2 a second down to 15, and every zombie kill heals 25. Keep killing or keep bleeding.",
      opts = { { "OFF", "0" }, { "ON", "1" } } },
    { name = "DIFFICULTY", dvar = "bw_rule_difficulty",
      desc = "How much damage zombies take from you. EASY x1.5, HARD x0.8, EXTREME x0.6, EXPERT x0.4. RANDOM: one of EASY..EXPERT, picked at the start of each match. NORMAL = the game's own.",
      opts = { { "NORMAL", "0" }, { "EASY", "1" }, { "HARD", "2" }, { "EXTREME", "3" }, { "EXPERT", "4" }, { "RANDOM", "5" } } },
    { name = "START ROUND", dvar = "bw_rule_start_round",
      desc = "Set before the match: at the first round the game jumps to this round, with round x 1,000 points (100,000 at most).",
      opts = { { "ROUND 1", "0" }, { "ROUND 10", "10" }, { "ROUND 25", "25" }, { "ROUND 50", "50" }, { "ROUND 100", "100" }, { "ROUND 255", "255" } } },
    { name = "POWER-UP DROPS", dvar = "bw_rule_drops",
      desc = "Extra power-ups from kills on top of the game's own drops. MORE: 5% a kill. LOTS: 15% a kill.",
      opts = { { "NORMAL", "0" }, { "MORE", "1" }, { "LOTS", "2" } } },
  }

  local P = { open = false, sel = 1, panel = nil, ads = false, msg = "" }

  -- 11-29 NATIVE PAGES: share the rows (read-only) with blackwing_native_pages_post.lua, which lists them in BO7's own
  -- Settings page and sets the same bw_rule_* dvars. Published on the existing BLACKWING_MENU table (no new global).
  local function publishRows()
    local BM = rawget(G, "BLACKWING_MENU")
    if type(BM) == "table" and BM.ruleRows ~= ROWS then BM.ruleRows = ROWS end
  end
  pcall(publishRows)

  local function optIndex(row)
    local v = getDvar(row.dvar, row.opts[1][2])
    for i, o in ipairs(row.opts) do
      if o[2] == v then return i end
    end
    return 1
  end

  local function closePanel()
    if P.panel then pcall(function() P.panel:closeTree() end) end
    P.panel = nil
  end

  -- same look as the F7 menu (blackwing_menu_post.lua)
  local W, ROW_H, HEADER_H = 900, 36, 124
  local X0, Y0 = 160, 60
  local H = HEADER_H + 20 + #ROWS * ROW_H + 140

  local function draw()
    closePanel()
    if not P.open then return end
    local scr = getScreen()
    if not scr then return end
    local p = LUI.UIElement.new()
    pcall(function() p:SetHandleMouse(false) end)
    pcall(function() p:setPriority(1250) end)
    p:SetAnchorsAndPosition(0, 1, 0, 1, X0, X0 + W, Y0, Y0 + H)
    scr:addElement(p)
    P.panel = p
    local font = makeFont()
    rect(p, 0x050912, 0.93, 0, W, 0, H)
    rect(p, 0x0b1526, 0.85, 0, W, 0, 74)
    rect(p, 0x2a405e, 0.90, 0, W, 0, 2)
    rect(p, 0x2a405e, 0.90, 0, W, H - 2, H)
    rect(p, 0x2a405e, 0.70, 0, 2, 0, H)
    rect(p, 0x2a405e, 0.70, W - 2, W, 0, H)
    local bm = getMat("blackwing_menu_banner")
    if bm then
      pcall(function()
        local img = LUI.UIImage.new()
        img:SetAnchorsAndPosition(0, 1, 0, 1, 2, W - 2, 2, 74)
        img:setImage(bm, 0)
        img:SetAlpha(0.28, 0)
        p:addElement(img)
      end)
    end
    label(p, font, 34, 0xffd24d, 0, 24, 560, 16, 56, "BLACKWING STATION")
    label(p, font, 14, 0xd8b85a, 2, 420, W - 24, 30, 52, "MATCH RULES")
    rect(p, 0x0d1729, 0.92, 2, W - 2, 74, 114)
    rect(p, 0xe8611a, 0.95, 24, 160, 78, 110)
    label(p, font, 16, 0x050912, 1, 24, 160, 84, 106, "RULES")
    label(p, font, 12, 0xc8d4e6, 2, 200, W - 24, 86, 104, inMatch() and "IN MATCH: CHANGES COUNT NOW" or "SET THESE BEFORE YOU START THE MATCH")

    local splitX = 420
    for i, row in ipairs(ROWS) do
      local y = HEADER_H + 10 + (i - 1) * ROW_H
      local sel = (i == P.sel)
      rect(p, sel and 0xe8611a or 0x101c30, sel and 0.30 or 0.65, 24, splitX - 4, y, y + ROW_H - 4)
      rect(p, sel and 0xe8611a or 0x101c30, sel and 0.45 or 0.65, splitX, W - 24, y, y + ROW_H - 4)
      if sel then rect(p, 0xe8611a, 0.95, 24, 28, y, y + ROW_H - 4) end
      label(p, font, 16, sel and 0xffd24d or 0xd8e0ec, 0, 38, splitX - 10, y + 7, y + 27, row.name)
      local oi = optIndex(row)
      label(p, font, 16, sel and 0xffffff or 0xc8d4e6, 1, splitX, W - 24, y + 7, y + 27, "< " .. row.opts[oi][1] .. " >")
    end
    local dy = HEADER_H + 20 + #ROWS * ROW_H
    rect(p, 0x0b1526, 0.85, 24, W - 24, dy, dy + 70)
    local cur = ROWS[P.sel]
    label(p, font, 16, 0xffd24d, 0, 36, W - 36, dy + 6, dy + 26, cur and cur.name or "")
    label(p, font, 13, 0xc8d4e6, 0, 36, W - 36, dy + 30, dy + 66, cur and cur.desc or "")
    local footer = "UP/DOWN: SELECT  |  LEFT/RIGHT/ENTER: CHANGE  |  ESC / F5 / B: CLOSE"
    if P.msg ~= "" then footer = P.msg .. "  |  " .. footer end
    label(p, font, 12, 0xd8b85a, 1, 24, W - 24, H - 36, H - 16, footer)
  end

  local function change(d)
    local row = ROWS[P.sel]
    if not row then return end
    local n = #row.opts
    local i = ((optIndex(row) - 1 + d) % n) + 1
    setDvar(row.dvar, row.opts[i][2])
    P.msg = row.name .. ": " .. row.opts[i][1]
    log(row.dvar .. " = " .. row.opts[i][2])
  end

  local hooked = nil
  local function hookInput()
    local api = field(LUI, "UIRoot")
    local orig = field(api, "QueueInput")
    if type(orig) ~= "function" or orig == hooked then return end
    local wrap
    wrap = function(root, c, rootName, down, button, bind, qualifier, x, y, reset, k, uiBind)
      if alive() and (tonumber(c) or 0) == 0 then
        pcall(publishRows)
        local handled = false
        local okh = pcall(function()
          local kn = tostring(k or ""):lower():gsub("^key_", "")
          local bn = tostring(button or ""):lower():gsub("^button_", "")
          local bd = (tostring(bind or "") .. " " .. tostring(uiBind or "")):lower()
          local isAds = (bn == "ltrig" or bn == "lt" or bn == "left_trigger" or bd:find("speed_throw", 1, true) or bd:find("+ads", 1, true))
          if isAds then
            if down == true then P.ads = true elseif down == false then P.ads = false end
          end
          local toggle = (kn == "f5" or bn == "f5") or (P.ads and not P.open and (bn == "up" or bn == "dpad_up"))
          if toggle then
            if down == true then
              P.open = not P.open; P.msg = ""
              pcall(draw)
            end
            handled = true
            return
          end
          if P.open and down == true then
            handled = true
            if kn == "escape" or kn == "backspace" or bn == "secondary" then
              P.open = false
            elseif kn == "uparrow" or kn == "up" or kn == "w" or bn == "up" or bn == "dpad_up" then
              P.sel = ((P.sel - 2) % #ROWS) + 1
            elseif kn == "downarrow" or kn == "down" or kn == "s" or bn == "down" or bn == "dpad_down" then
              P.sel = (P.sel % #ROWS) + 1
            elseif kn == "leftarrow" or kn == "left" or kn == "a" or bn == "left" or bn == "dpad_left" then
              change(-1)
            elseif kn == "rightarrow" or kn == "right" or kn == "d" or bn == "right" or bn == "dpad_right"
                or kn == "enter" or kn == "return" or kn == "kp_enter" or kn == "space" or bn == "primary" then
              change(1)
            else
              handled = false
            end
            if handled then pcall(draw) end
          end
        end)
        if okh and handled then return true end
      end
      return orig(root, c, rootName, down, button, bind, qualifier, x, y, reset, k, uiBind)
    end
    pcall(function() api.QueueInput = wrap end)
    if field(api, "QueueInput") ~= wrap and type(hashName) == "function" then
      pcall(function() api[hashName("QueueInput")] = wrap end)
    end
    -- hook once; the F7 menu re-wraps around this one, which keeps both working
    hooked = field(api, "QueueInput")
    log("input hook installed verified=" .. tostring(hooked == wrap) .. " (F5 rules page)")
  end

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    pcall(K.onRequire, function()
      if alive() and hooked == nil then pcall(hookInput) end
    end)
  end
  pcall(hookInput)
  log("rules page loaded (F5)")
end
