-- Blackwing Station: Outbreak - QoL HUD: ZOMBIE COUNTER + POINT SHARING prompts (BO7 Kronos), 11-29.
-- GSC: mods/blackwing_menu/scripts/zm_blackwing_qol.gsc. Lua and GSC talk only through dvars:
--   bw_zleft      zombies still to kill this round ("" = hidden), written by the GSC every 0.5 s
--   bw_zcount     1 = counter on (default), 0 = off            bw_enabled 0 = every Blackwing feature off
--   bw_qol_hint   the host's prompt: "give|pct|amt|name" (crouched, looking at a teammate / holding) or
--                 "drop|pct|amt|" (holding, nobody in sight) or "" (none)
--   bw_qol_msg_seq + bw_qol_msg_<seq % 16> = "seq|text"   ring buffer of the host's toasts ("+1000 from Name")
--   bw_qol_dbg    GSC checkpoints, copied to the log ("k1 mod: blackwing qol: gsc ...")
--   bw_zcount_x / bw_zcount_y   optional pixel nudge for the counter (every HUD), default 0
--   bw_zcount_style  "bo3" (default) = the BO3 mod's top-right block on every HUD: ZOMBIES n / HITS taken / total /
--                    TURNED x / y (bw_qol_hits + bw_qol_turned from the GSC; a line with "" is left out);
--                    "theme" = the per-theme counters below (BO7 plate top left on the normal HUD)
--   bw_zcount_team   BO3 block team line: "split" (default) PLAYERS n + COMPUTERS n | "one" TEAM n + m | "off";
--                    from bw_qol_team "players|computers" (GSC: level.players count | bw_comp_count), 0 = line hidden
-- Counter look: one per HUD theme. Every blackwing_hud_styles theme calls BLACKWING_QOL.themeBuilt(style, root, ctrl)
-- from its themeBuild (one line), and the counter is built INSIDE that theme's root in that theme's colours, right by
-- its round number (it closes with the theme). With the normal BO7 HUD (no theme root attached) a BO7-style plate
-- is drawn top left, under the minimap, on the screen root. The bottom perk row (centre, y 948-996, 2nd line 897-945)
-- stays clear: the bottom-left themes put the counter at y 866-902, x 12-336 (a 2nd perk line only reaches that far
-- left with 65+ perks).
-- The one global is BLACKWING_QOL (rawset, on purpose: the themes and the native settings pages find it).
-- BLACKWING_QOL.rows = the settings rows ({ name, dvar, desc, opts }, the same shape as BLACKWING_MENU.ruleRows).
do
  local G = _G
  local old = rawget(G, "BLACKWING_QOL")
  if type(old) == "table" then
    old.alive = false
    if type(old.drop) == "function" then pcall(old.drop) end
  end
  local Q = { alive = true, ms = 0, themes = {}, toasts = {}, lastSeq = nil }
  -- 11-29 PERK ICON SIZE: picks made while their dvar does not exist yet (frontend before the first match) live here,
  -- carried over when this file reloads (no extra global)
  Q.mem = (type(old) == "table" and type(old.mem) == "table") and old.mem or {}
  Q.pushed = (type(old) == "table" and type(old.pushed) == "table") and old.pushed or {}
  rawset(G, "BLACKWING_QOL", Q)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing qol: " .. tostring(s)) end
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

  -- ---------------------------------------------------------------- 11-29 PERK ICON SIZE (bw_perk_scale)
  -- bw_perk_scale = perk row icon size in percent (70 / 85 / 100 / 125 / 150, default 100), read by
  -- blackwing_menu_post.lua refreshPerksHud through BLACKWING_QOL.perkScale(). Lua cannot create the dvar:
  -- zm_blackwing_qol.gsc bw_qol_store_loop creates it at match start from the Kronos store file
  -- kronos/blackwing_qol/settings.json and saves changes back, so the pick survives a restart. A pick made before
  -- the dvar exists waits in Q.mem and is pushed into the dvar within 1 s once it does (tick below).
  local PERK_SCALES = { 70, 85, 100, 125, 150 }
  local function dkeyQ(name)
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then return h end
    end
    return name
  end
  local function rawDvar(name)
    local f = field(rawget(G, "Dvar"), "GetDvarString") or field(rawget(G, "Dvar"), "0x254084d7ca2317bb")
    if type(f) ~= "function" then return nil end
    local ok, v = pcall(f, dkeyQ(name))
    if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    return nil
  end
  local function writeDvar(name, val)
    local s = tostring(val)
    local f = field(rawget(G, "Dvar"), "SetDvarString")
    if type(f) == "function" then pcall(f, dkeyQ(name), s) end
    if rawDvar(name) ~= s then
      local exec = field(rawget(G, "Engine"), "ExecNow") or field(rawget(G, "Engine"), "0xeb81a5136c5503e4")
      if type(exec) == "function" then pcall(exec, "set " .. name .. " \"" .. s .. "\"", 0) end
    end
    return rawDvar(name) == s
  end
  local function validScale(v)
    local n = tonumber(v)
    if not n then return nil end
    for _, p in ipairs(PERK_SCALES) do if p == n then return n end end
    return nil
  end
  -- the scale in percent (number) the perk row should use now
  function Q.perkScale()
    local k = "bw_perk_scale"
    local mv = validScale(Q.mem[k])
    if mv and Q.mem[k] ~= Q.pushed[k] then return mv end   -- a pick still waiting to reach the dvar
    return validScale(rawDvar(k)) or mv or 100
  end
  function Q.setPerkScale(v)
    local n = validScale(v)
    if not n then return false end
    local s = tostring(n)
    Q.mem.bw_perk_scale = s
    if writeDvar("bw_perk_scale", s) then Q.pushed.bw_perk_scale = s end
    log("settings: perk icon size " .. s .. "% (" .. (Q.pushed.bw_perk_scale == s and "dvar written" or "kept, the dvar is made at match start") .. ")")
    return true
  end
  function Q.perkScaleNames() return { { "TINY 70%", "70" }, { "SMALL 85%", "85" }, { "NORMAL 100%", "100" }, { "LARGE 125%", "125" }, { "EXTRA LARGE 150%", "150" } } end
  -- once a second: memory -> dvar (only a pick changed here since the last good push), else adopt the dvar's value
  local function pushSaved()
    for _, k in ipairs({ "bw_perk_scale", "bw_startroom_pick" }) do
      local mv, dv = Q.mem[k], rawDvar(k)
      if dv ~= nil then
        if mv ~= nil and mv ~= Q.pushed[k] then
          if writeDvar(k, mv) then Q.pushed[k] = mv; log("pushed " .. k .. " = " .. mv .. " into the dvar") end
        elseif dv ~= mv then
          Q.mem[k] = dv; Q.pushed[k] = dv
        end
      end
    end
  end

  local function inMatch()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    return ok and v == false
  end

  local function isZombies()
    local K = rawget(G, "KRONOS")
    local f = type(K) == "table" and K.gametype
    if type(f) ~= "function" then return true end
    local ok, gt = pcall(f)
    if not ok or gt == nil then return true end
    return tostring(gt):lower():sub(1, 2) == "zm"
  end

  local function getScreen()
    local L = rawget(G, "LUI")
    local getRoot = field(L, "GetRoot")
    if type(getRoot) == "function" then
      local ok, r = pcall(getRoot)
      if ok and r ~= nil then return r end
    end
    return field(L, "primaryRoot")
  end

  local function attached(e)
    if e == nil then return false end
    local ok, p = pcall(function() return e:getParent() end)
    return ok and p ~= nil
  end

  local function close(e)
    if e ~= nil then pcall(function() e:closeTree() end) end
  end

  local function C(r, g, b) return math.floor(r * 255 + 0.5) * 65536 + math.floor(g * 255 + 0.5) * 256 + math.floor(b * 255 + 0.5) end
  local WHITE, BLACK = C(1, 1, 1), 0

  local function font()
    local f = rawget(G, "FONT_HANDLE")
    return field(f, "PrimaryBold") or field(f, "TertiaryMedium") or field(f, "SecondaryRegular")
  end

  local function newText()
    local L = rawget(G, "LUI")
    local cls = type(L) == "table" and (rawget(L, "UIStyledText") or field(L, "UIStyledText") or field(L, "UIText"))
    if type(cls) ~= "table" or type(cls.new) ~= "function" then error("no LUI text widget", 0) end
    return cls.new()
  end

  local function newElem(kind)
    local L = rawget(G, "LUI")
    local cls = field(L, kind)
    if type(cls) ~= "table" or type(cls.new) ~= "function" then error("no LUI " .. tostring(kind), 0) end
    return cls.new()
  end

  local function passive(e)
    pcall(function() e:SetHandleMouse(false) end)
    pcall(function() e:setFocusable(false) end)
  end

  -- inner boxes are top-left anchored, in pixels of the parent
  local function box(e, l, r, t, b) e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b) end

  local function rect(p, rgb, a, l, r, t, b)
    local e = newElem("UIImage")
    box(e, l, r, t, b)
    pcall(function() e:SetRGB(rgb, 0) end)
    pcall(function() e:SetAlpha(a, 0) end)
    p:addElement(e)
    return e
  end

  local function text(p, size, rgb, align, l, r, t, b)
    local e = newText()
    box(e, l, r, t, b)
    local f = font()
    if f then pcall(function() e:SetFont(f) end) end
    pcall(function() e:SetFontSize(size) end)
    pcall(function() e:SetAlignment(align) end)
    pcall(function() e:SetRGB(rgb, 0) end)
    pcall(function() e:setText("") end)
    p:addElement(e)
    return e
  end

  -- text + optional 2 px black shadow; o.set(str, rgb), o.alpha(a)
  local function label(p, size, rgb, align, l, r, t, b, shadow)
    local sh = shadow and text(p, size, BLACK, align, l + 2, r + 2, t + 2, b + 2) or nil
    local fg = text(p, size, rgb, align, l, r, t, b)
    local o = { last = nil, col = rgb }
    if sh then pcall(function() sh:SetAlpha(0.75, 0) end) end
    function o.set(s, col)
      s = tostring(s or "")
      if s ~= o.last then
        o.last = s
        pcall(function() fg:setText(s) end)
        if sh then pcall(function() sh:setText(s) end) end
      end
      if col and col ~= o.col then o.col = col; pcall(function() fg:SetRGB(col, 0) end) end
    end
    function o.move(l2, r2, t2, b2)
      pcall(function() box(fg, l2, r2, t2, b2) end)
      if sh then pcall(function() box(sh, l2 + 2, r2 + 2, t2 + 2, b2 + 2) end) end
    end
    return o
  end

  -- ---------------------------------------------------------------- the counter, one look per HUD theme
  -- a = corner of the theme root the box hangs from ("tl" "tr" "bl" "br" "tc"); l r t b = the box in pixels from it
  -- (1920x1080, the numbers the theme itself uses for its round). numFirst = "24 ZOMBIES" (left HUDs), else
  -- "ZOMBIES LEFT  24" with the number on the right edge (right HUDs). labAlign 0 left / 2 right. plate / accent optional.
  local STYLES = {
    -- normal BO7 HUD: dark plate + red edge under the minimap (217 px, top left), above the quest tracker (y 315)
    default = { a = "tl", l = 36, r = 276, t = 256, b = 298, plate = { C(0.04, 0.06, 0.08), 0.62 }, accent = { C(0.86, 0.16, 0.16), 0.95 },
      label = "ZOMBIES LEFT", lsize = 15, lrgb = C(0.72, 0.78, 0.82), nsize = 30, nrgb = WHITE, low = C(1, 0.82, 0.3), labAlign = 0 },
    -- Black Ops 7 (Blackwing): the slate plate + cyan edge of its round plate, right under it
    t11 = { a = "tr", l = -294, r = -24, t = 134, b = 174, plate = { C(0.04, 0.06, 0.09), 0.55 }, accent = { C(0.08, 0.78, 0.94), 0.9 },
      label = "ZOMBIES LEFT", lsize = 15, lrgb = C(0.72, 0.86, 0.96), nsize = 30, nrgb = WHITE, low = C(0.98, 0.72, 0.16), labAlign = 0 },
    -- Black Ops 6: grey label + white number with shadow under the big red numeral
    t10 = { a = "tr", l = -300, r = -30, t = 172, b = 208, shadow = true,
      label = "ZOMBIES", lsize = 20, lrgb = C(0.8, 0.8, 0.8), nsize = 30, nrgb = WHITE, low = C(0.9, 0.8, 0.2), labAlign = 2 },
    -- Black Ops 4: under the blood-red number top left
    t8 = { a = "tl", l = 42, r = 330, t = 136, b = 172, shadow = true, numFirst = true,
      label = "ZOMBIES", lsize = 18, lrgb = C(0.85, 0.85, 0.85), nsize = 30, nrgb = WHITE, low = C(1, 0.33, 0.33), labAlign = 0 },
    -- Black Ops 2: over the chalk tallies bottom left (clear of the perk row and its 2nd line)
    t6 = { a = "bl", l = 36, r = 336, t = -214, b = -178, shadow = true, numFirst = true,
      label = "ZOMBIES", lsize = 18, lrgb = WHITE, nsize = 30, nrgb = C(0.86, 0.12, 0.1), low = C(1, 0.86, 0.2), labAlign = 0 },
    -- Black Ops 1: chalk red over the tallies bottom left
    t5 = { a = "bl", l = 24, r = 324, t = -214, b = -178, shadow = true, numFirst = true,
      label = "ZOMBIES", lsize = 18, lrgb = C(0.85, 0.8, 0.75), nsize = 30, nrgb = C(0.71, 0.21, 0.21), low = C(1, 0.5, 0.3), labAlign = 0 },
    -- World at War: same corner, WaW red
    t4 = { a = "bl", l = 12, r = 312, t = -214, b = -178, shadow = true, numFirst = true,
      label = "ZOMBIES", lsize = 18, lrgb = WHITE, nsize = 30, nrgb = C(0.71, 0.21, 0.21), low = C(1, 0.5, 0.3), labAlign = 0 },
    -- WWII: cream, under the round top left
    s2 = { a = "tl", l = 10, r = 300, t = 138, b = 170, shadow = true, numFirst = true,
      label = "ZOMBIES", lsize = 18, lrgb = C(0.66, 0.66, 0.66), nsize = 28, nrgb = C(0.89, 0.87, 0.76), low = C(1, 0.22, 0.22), labAlign = 0 },
    -- Vanguard: red number, grey label, under the glowing round top right
    s4 = { a = "tr", l = -300, r = -45, t = 142, b = 176, shadow = true,
      label = "ZOMBIES", lsize = 18, lrgb = C(0.85, 0.85, 0.85), nsize = 30, nrgb = C(0.85, 0.30, 0.21), low = C(1, 0.62, 0.17), labAlign = 2 },
    -- Infinite Warfare: pink label, white number under the clapboard top right
    iw7 = { a = "tr", l = -300, r = -20, t = 224, b = 258, shadow = true,
      label = "ZOMBIES", lsize = 18, lrgb = C(0.85, 0.16, 0.47), nsize = 30, nrgb = WHITE, low = C(1, 0.22, 0.22), labAlign = 2 },
    -- MW Remastered: white with shadow under the big round top left
    h1 = { a = "tl", l = 20, r = 300, t = 134, b = 168, shadow = true, numFirst = true,
      label = "ZOMBIES", lsize = 18, lrgb = WHITE, nsize = 30, nrgb = WHITE, low = C(0.94, 0.21, 0.27), labAlign = 0 },
    -- CS:GO: small black box under the round, top centre
    csgo = { a = "tc", l = -70, r = 70, t = 60, b = 84, plate = { BLACK, 0.5 }, numFirst = true,
      label = "LEFT", lsize = 14, lrgb = C(0.9, 0.9, 0.9), nsize = 18, nrgb = C(0.9, 0.9, 0.9), low = C(1, 0.11, 0.11), labAlign = 0 },
  }
  Q.STYLES = STYLES

  local ANCH = { tl = { 0, 1, 0, 1 }, tr = { 1, 0, 0, 1 }, bl = { 0, 1, 1, 0 }, br = { 1, 0, 1, 0 }, tc = { 0.5, 0.5, 0, 1 } }

  local function nudge()
    return tonumber(getDvar("bw_zcount_x", "0")) or 0, tonumber(getDvar("bw_zcount_y", "0")) or 0
  end

  local function placeCounter(c)
    local q = ANCH[c.cfg.a] or ANCH.tl
    local dx, dy = nudge()
    c.dx, c.dy = dx, dy
    c.el:SetAnchorsAndPosition(q[1], q[2], q[3], q[4], c.cfg.l + dx, c.cfg.r + dx, c.cfg.t + dy, c.cfg.b + dy)
  end

  local function buildCounter(parent, style)
    local cfg = STYLES[style] or STYLES.default
    local el = newElem("UIElement")
    passive(el)
    pcall(function() el:setPriority(899) end)
    local c = { el = el, cfg = cfg, style = style, shown = nil }
    placeCounter(c)
    parent:addElement(el)
    local w, h = cfg.r - cfg.l, cfg.b - cfg.t
    if cfg.plate then rect(el, cfg.plate[1], cfg.plate[2], 0, w, 0, h) end
    if cfg.accent then rect(el, cfg.accent[1], cfg.accent[2], 0, 4, 0, h) end
    local pad = cfg.accent and 12 or (cfg.plate and 8 or 0)
    local nw = math.floor(cfg.nsize * 2.4)
    local nt = math.floor((h - cfg.nsize) / 2) - 2
    local lt = math.floor((h - cfg.lsize) / 2)
    if cfg.numFirst then
      c.num = label(el, cfg.nsize, cfg.nrgb, 0, pad, pad + nw, nt, nt + cfg.nsize + 4, cfg.shadow)
      -- the label sits right after the digits: moved in set() once the digit count is known
      c.lab = label(el, cfg.lsize, cfg.lrgb, 0, pad, w - pad, lt, lt + cfg.lsize + 4, cfg.shadow)
      c.labBox = { pad = pad, w = w, lt = lt }
    else
      c.num = label(el, cfg.nsize, cfg.nrgb, 2, w - pad - nw, w - pad, nt, nt + cfg.nsize + 4, cfg.shadow)
      c.lab = label(el, cfg.lsize, cfg.lrgb, cfg.labAlign or 0, pad, w - pad - nw - 8, lt, lt + cfg.lsize + 4, cfg.shadow)
    end
    c.lab.set(cfg.label)
    pcall(function() el:SetAlpha(0, 0) end)
    return c
  end

  -- numFirst: the label starts after the digits (about 0.6 of the font size per digit)
  local function moveLabel(c, digits)
    if not c.labBox or c.labDigits == digits then return end
    c.labDigits = digits
    local cfg, lb = c.cfg, c.labBox
    local x = lb.pad + math.floor(digits * cfg.nsize * 0.62) + 10
    c.lab.move(x, lb.w - lb.pad, lb.lt, lb.lt + cfg.lsize + 4)
  end

  local function setCounter(c, on, txt)
    if c == nil then return end
    local show = on and txt ~= nil and txt ~= ""
    if show ~= c.shown then
      c.shown = show
      pcall(function() c.el:SetAlpha(show and 1 or 0, 150) end)
    end
    if not show then return end
    local dx, dy = nudge()
    if dx ~= c.dx or dy ~= c.dy then pcall(placeCounter, c) end
    local n = tonumber(txt)
    local col = c.cfg.nrgb
    if n and n > 0 and n <= 3 and c.cfg.low then col = c.cfg.low end
    c.num.set(txt, col)
    if c.labBox then pcall(moveLabel, c, #tostring(txt)) end
  end

  -- called by every blackwing_hud_styles theme from its themeBuild (root = the theme's root element)
  function Q.themeBuilt(style, root, ctrl)
    if not Q.alive or root == nil then return end
    local ok, c = pcall(buildCounter, root, tostring(style or ""))
    if ok and c then
      Q.themes[#Q.themes + 1] = { root = root, c = c, style = style, ctrl = ctrl }
      log("counter: built in HUD theme " .. tostring(style))
    else
      log("counter: theme " .. tostring(style) .. " build err " .. tostring(c))
    end
  end

  local function dropDefault()
    if Q.def then close(Q.def.el) end
    Q.def, Q.defRoot = nil, nil
  end

  -- ---------------------------------------------------------------- BO3 layout (bw_zcount_style "bo3", the default)
  -- Owner 11-29: "like how BO3 is". The BO3 mod's sheets/hud.json "counter" (outbreak_hud.gsc counter_setup) on its
  -- 1280x720 screen, x1.5 for BO7's 1920x1080: right_margin 40, top_y 60, line_height 26, label_width 110,
  -- digits 5 x digit_width 16, label_gap 8. Each line = a label box + a number box ending at the right margin, both
  -- centred, plain white HUD text:  ZOMBIES n  /  HITS taken / total  /  TURNED x / y (only while TURNED is on).
  -- BO3's quest line (quest_y 240) is left out: BO7 shows its own quest tracker (top left) and we publish no quest text.
  -- With a top-right HUD theme up (BO7 Blackwing, BO6, Vanguard, IW) the block starts under that theme's round.
  local B3 = { S = 1.5, right_margin = 40, top_y = 60, line_height = 26, label_width = 110, digits = 5, digit_width = 16,
    label_gap = 8, lsize = 22, nsize = 26, rgb = WHITE }
  do
    local s = B3.S
    B3.right = 1920 - B3.right_margin * s                  -- 1860
    B3.numW = B3.digits * B3.digit_width * s                -- 120
    B3.labW = B3.label_width * s                            -- 165
    B3.labX = B3.right - B3.numW - B3.label_gap * s - B3.labW  -- 1563
    B3.y0 = B3.top_y * s                                    -- 90
    B3.lh = B3.line_height * s                              -- 39
  end
  Q.B3 = B3

  local function bo3Place(b, y0)
    b.y0 = y0
    for i, row in ipairs(b.rows) do
      local t = y0 + (i - 1) * B3.lh
      row.lab.move(B3.labX, B3.labX + B3.labW, t + (B3.lh - B3.lsize) / 2 - 2, t + (B3.lh - B3.lsize) / 2 + B3.lsize + 2)
      row.num.move(B3.right - B3.numW, B3.right, t + (B3.lh - B3.nsize) / 2 - 2, t + (B3.lh - B3.nsize) / 2 + B3.nsize + 2)
    end
  end

  local function buildBo3(scr)
    local el = newElem("UIElement")
    passive(el)
    pcall(function() el:setPriority(899) end)
    el:SetAnchorsAndPosition(0, 1, 0, 1, 0, 1920, 0, 1080)
    scr:addElement(el)
    local b = { el = el, rows = {}, bo3 = true, shown = {} }
    for i, name in ipairs({ "ZOMBIES", "HITS", "PLAYERS", "COMPUTERS", "TURNED" }) do
      local row = { lab = label(el, B3.lsize, B3.rgb, 1, 0, 10, 0, 10, true), num = label(el, B3.nsize, B3.rgb, 1, 0, 10, 0, 10, true), name = name }
      b.rows[i] = row
    end
    bo3Place(b, B3.y0)
    return b
  end

  -- vals = { zombies, hits, players, computers, turned }: "" hides that line; lines below a hidden one move up.
  -- names (optional) = a label per line instead of the row's own (the one-line TEAM form)
  local function setBo3(b, on, vals, y0, names)
    local dx, dy = nudge()
    y0 = y0 + dy
    local key = tostring(on) .. "|" .. table.concat(vals, "|") .. "|" .. tostring(y0) .. "|" .. tostring(dx) .. "|" .. table.concat(names or {}, "|")
    if key == b.key then return end
    b.key = key
    pcall(function() b.el:SetAnchorsAndPosition(0, 1, 0, 1, dx, 1920 + dx, 0, 1080) end)
    local slot = 0
    for i, row in ipairs(b.rows) do
      local v = vals[i] or ""
      local show = on and v ~= ""
      if show then
        slot = slot + 1
        local t = y0 + (slot - 1) * B3.lh
        row.lab.move(B3.labX, B3.labX + B3.labW, t + (B3.lh - B3.lsize) / 2 - 2, t + (B3.lh - B3.lsize) / 2 + B3.lsize + 2)
        row.num.move(B3.right - B3.numW, B3.right, t + (B3.lh - B3.nsize) / 2 - 2, t + (B3.lh - B3.nsize) / 2 + B3.nsize + 2)
        row.lab.set((names and names[i]) or row.name)
        row.num.set(v)
      else
        row.lab.set("")
        row.num.set("")
      end
    end
    pcall(function() b.el:SetAlpha(on and 1 or 0, 0) end)
  end

  -- ---------------------------------------------------------------- host prompt + toasts (screen root, centre)
  local function dropHint()
    if Q.hint then close(Q.hint.el) end
    Q.hint, Q.hintRoot, Q.hintKey = nil, nil, nil
  end

  local function buildHint(scr)
    local el = newElem("UIElement")
    passive(el)
    pcall(function() el:setPriority(906) end)
    box(el, 700, 1220, 600, 652)
    scr:addElement(el)
    local h = { el = el }
    rect(el, C(0.04, 0.06, 0.08), 0.68, 0, 520, 0, 52)
    rect(el, C(0.86, 0.16, 0.16), 0.95, 0, 4, 0, 52)
    h.txt = label(el, 17, WHITE, 1, 10, 510, 8, 30, false)
    h.barBg = rect(el, C(0.25, 0.27, 0.3), 0.8, 60, 460, 36, 42)
    h.bar = rect(el, C(1, 0.82, 0.3), 0.95, 60, 61, 36, 42)
    return h
  end

  local function commas(n)
    local s = tostring(math.floor(tonumber(n) or 0))
    local out = s:reverse():gsub("(%d%d%d)", "%1,"):reverse()
    if out:sub(1, 1) == "," then out = out:sub(2) end
    return out
  end

  local function refreshHint(scr)
    local raw = getDvar("bw_qol_hint", "")
    local mode, pct, amt, name = string.match(raw, "^(%a+)|(%d+)|(%d+)|(.*)$")
    if not mode or getDvar("bw_pointshare", "1") == "0" then
      if Q.hint then dropHint() end
      if Q.hintMode then log("hint: off"); Q.hintMode = nil end
      return
    end
    if not Q.hint or Q.hintRoot ~= scr or not attached(Q.hint.el) then
      dropHint()
      local ok, h = pcall(buildHint, scr)
      if not ok then log("hint build err " .. tostring(h)); return end
      Q.hint, Q.hintRoot = h, scr
    end
    if Q.hintKey == raw then return end
    Q.hintKey = raw
    local p = math.max(0, math.min(100, tonumber(pct) or 0))
    local who = (name and name ~= "") and name:sub(1, 20) or "teammate"
    local s
    if mode == "give" and p <= 0 then
      s = "HOLD USE (CROUCHED) TO GIVE " .. commas(amt) .. " TO " .. who:upper()
    elseif mode == "give" then
      s = "GIVING " .. commas(amt) .. " TO " .. who:upper()
    else
      s = "DROPPING " .. commas(amt) .. " ESSENCE"
    end
    Q.hint.txt.set(s)
    pcall(function() Q.hint.barBg:SetAlpha(p > 0 and 0.8 or 0, 0) end)
    pcall(function() Q.hint.bar:SetAlpha(p > 0 and 0.95 or 0, 0) end)
    pcall(function() box(Q.hint.bar, 60, 60 + math.max(1, math.floor(400 * p / 100)), 36, 42) end)
    local key = mode .. (p > 0 and "-hold" or "")
    if key ~= Q.hintMode then Q.hintMode = key; log("hint: " .. s) end
  end

  local function dropToasts()
    for _, t in ipairs(Q.toasts) do close(t.el) end
    Q.toasts = {}
  end

  local function layoutToasts()
    for i, t in ipairs(Q.toasts) do
      local top = 700 - (#Q.toasts - i) * 40
      pcall(function() box(t.el, 760, 1160, top, top + 34) end)
    end
  end

  local function addToast(scr, s)
    local ok, err = pcall(function()
      local el = newElem("UIElement")
      passive(el)
      pcall(function() el:setPriority(907) end)
      box(el, 760, 1160, 700, 734)
      scr:addElement(el)
      local gold = s:sub(1, 1) == "+"
      rect(el, C(0.04, 0.06, 0.08), 0.72, 0, 400, 0, 34)
      rect(el, gold and C(1, 0.82, 0.3) or C(0.86, 0.16, 0.16), 0.95, 0, 4, 0, 34)
      local t = label(el, 17, gold and C(1, 0.86, 0.36) or WHITE, 1, 10, 390, 7, 29, false)
      t.set(s)
      Q.toasts[#Q.toasts + 1] = { el = el, born = Q.ms, root = scr }
      while #Q.toasts > 3 do
        close(Q.toasts[1].el)
        table.remove(Q.toasts, 1)
      end
      layoutToasts()
    end)
    if not ok then log("toast err " .. tostring(err)) end
  end

  local function refreshToasts(scr)
    -- drain the ring buffer (the GSC can send several in one frame)
    local latest = tonumber(getDvar("bw_qol_msg_seq", "0")) or 0
    if Q.lastSeq == nil then Q.lastSeq = latest end -- left over from an earlier match: skip
    if latest < Q.lastSeq then Q.lastSeq = 0 end    -- new match
    if latest - Q.lastSeq > 16 then Q.lastSeq = latest - 16 end
    while Q.lastSeq < latest do
      Q.lastSeq = Q.lastSeq + 1
      local raw = getDvar("bw_qol_msg_" .. tostring(Q.lastSeq % 16), "")
      local seq, msg = string.match(raw, "^(%d+)|(.+)$")
      if tonumber(seq) == Q.lastSeq and msg then
        log("toast: " .. msg)
        addToast(scr, msg)
      end
    end
    -- age: 3.5 s, fading out over the last 0.5 s
    local keep, changed = {}, false
    for _, t in ipairs(Q.toasts) do
      local age = Q.ms - t.born
      if age >= 3500 or t.root ~= scr or not attached(t.el) then
        close(t.el); changed = true
      else
        if age >= 3000 and not t.fading then
          t.fading = true
          pcall(function() t.el:SetAlpha(0, 500) end)
        end
        keep[#keep + 1] = t
      end
    end
    Q.toasts = keep
    if changed then layoutToasts() end
  end

  -- ---------------------------------------------------------------- the 100 ms loop
  local lastDbg = nil
  local function tick()
    Q.ms = Q.ms + 100
    if Q.ms % 1000 == 0 then
      pcall(pushSaved)
      local st = rawDvar("bw_qol_store")
      if st and st ~= Q.lastStore then Q.lastStore = st; log("gsc store: " .. st) end
    end
    if not inMatch() or not isZombies() then
      if Q.def then dropDefault() end
      if Q.hint then dropHint() end
      if #Q.toasts > 0 then dropToasts() end
      Q.lastSeq = nil
      return
    end
    local scr = getScreen()
    local on = getDvar("bw_zcount", "1") ~= "0" and getDvar("bw_enabled", "1") ~= "0"
    local txt = getDvar("bw_zleft", "")
    local bo3 = getDvar("bw_zcount_style", "bo3") ~= "theme"
    -- theme counters (closed with their theme); a live one means the normal BO7 HUD is not up.
    -- In the BO3 layout they stay built but hidden, so switching the style back shows them at once.
    local live, themed, trTop = {}, false, nil
    for _, rec in ipairs(Q.themes) do
      if attached(rec.root) then
        live[#live + 1] = rec
        themed = true
        setCounter(rec.c, on and not bo3, txt)
        if rec.c and rec.c.cfg and rec.c.cfg.a == "tr" and rec.c.cfg.t then
          trTop = math.max(trTop or 0, rec.c.cfg.t + 6)
        end
      end
    end
    if #live ~= #Q.themes then Q.themes = live end
    if bo3 ~= Q.bo3Mode then
      Q.bo3Mode = bo3
      if Q.def then dropDefault() end
      log("counter style: " .. (bo3 and "bo3 (top right block: ZOMBIES / HITS / TURNED)" or "theme"))
    end
    if bo3 then
      if scr and (not Q.def or not Q.def.bo3 or Q.defRoot ~= scr or not attached(Q.def.el)) then
        dropDefault()
        local ok, b = pcall(buildBo3, scr)
        if ok and b then
          Q.def, Q.defRoot = b, scr
          log("counter: BO3 block built (top right, x " .. math.floor(B3.labX) .. "-" .. math.floor(B3.right) .. ", y " .. math.floor(B3.y0) .. ")")
        elseif Q.lastDefErr ~= tostring(b) then
          Q.lastDefErr = tostring(b)
          log("counter: BO3 block build err " .. tostring(b))
        end
      end
      if Q.def and Q.def.bo3 then
        local y0 = math.max(B3.y0, trTop or 0)
        -- team line (owner 11-29): bw_qol_team "players|computers" from the GSC; bw_zcount_team split (PLAYERS n +
        -- COMPUTERS n, default) | one (TEAM n + m) | off. A line with 0 is left out.
        local tp, tc = string.match(getDvar("bw_qol_team", ""), "^(%d+)|(%d+)$")
        tp, tc = tonumber(tp) or 0, tonumber(tc) or 0
        local tmode = getDvar("bw_zcount_team", "split")
        local pl, co, names = "", "", nil
        if tmode == "one" then
          if tp > 0 or tc > 0 then pl = (tc > 0) and (tostring(tp) .. " + " .. tostring(tc)) or tostring(tp) end
          names = { nil, nil, "TEAM" }
        elseif tmode ~= "off" then
          if tp > 0 then pl = tostring(tp) end
          if tc > 0 then co = tostring(tc) end
        end
        local vals = { txt, getDvar("bw_qol_hits", ""), pl, co, getDvar("bw_qol_turned", "") }
        pcall(setBo3, Q.def, on and txt ~= "", vals, y0, names)
        local teamKey = (on and txt ~= "" and (pl ~= "" or co ~= "")) and (tmode .. " " .. pl .. " / " .. co) or ""
        if teamKey ~= (Q.lastTeamKey or "") then
          if teamKey ~= "" and (Q.lastTeamKey or "") == "" then
            log("counter: team line shown (" .. tmode .. ": players " .. tp .. ", computers " .. tc .. ")")
          elseif teamKey == "" then
            log("counter: team line hidden")
          end
          Q.lastTeamKey = teamKey
        end
        if y0 ~= Q.lastBo3Y then
          Q.lastBo3Y = y0
          log("counter: BO3 block at y " .. math.floor(y0) .. (trTop and " (under the HUD theme's round)" or ""))
        end
      end
    elseif themed then
      if Q.def then dropDefault(); log("counter: HUD theme up, BO7 counter removed") end
    elseif scr then
      if not Q.def or Q.defRoot ~= scr or not attached(Q.def.el) then
        dropDefault()
        local ok, c = pcall(buildCounter, scr, "default")
        if ok and c then
          Q.def, Q.defRoot = c, scr
          log("counter: built for the BO7 HUD (top left, under the minimap)")
        elseif Q.lastDefErr ~= tostring(c) then
          Q.lastDefErr = tostring(c)
          log("counter: build err " .. tostring(c))
        end
      end
      setCounter(Q.def, on, txt)
    end
    if scr then
      pcall(refreshHint, scr)
      pcall(refreshToasts, scr)
    end
    local dbg = getDvar("bw_qol_dbg", "")
    if dbg ~= lastDbg then
      lastDbg = dbg
      if dbg ~= "" then log("gsc: " .. dbg) end
    end
    if txt ~= Q.lastLoggedLeft and (txt == "" or txt == "0" or Q.lastLoggedLeft == nil or Q.lastLoggedLeft == "") then
      log("zombies left: " .. (txt == "" and "(hidden)" or txt))
    end
    Q.lastLoggedLeft = txt
  end

  local function startTimer()
    if not Q.alive then return end
    local scr = getScreen()
    if not scr then return end
    if Q.timer then
      if attached(Q.timer) then
        local ok, par = pcall(function() return Q.timer:getParent() end)
        if ok and par == scr then return end
      end
      close(Q.timer)
      Q.timer = nil
    end
    pcall(function()
      local t = newElem("UIElement")
      passive(t)
      scr:addElement(t)
      Q.timer = t
      local lastErr
      local function loop()
        if not Q.alive or Q.timer ~= t then return end
        local ok, err = pcall(tick)
        if not ok and tostring(err) ~= lastErr then lastErr = tostring(err); log("tick err " .. lastErr) end
        local okw, anim = pcall(function() return t:Wait(100) end)
        if okw and anim then anim.onComplete = function() pcall(loop) end else Q.timer = nil end
      end
      loop()
    end)
  end

  Q.drop = function()
    close(Q.timer); Q.timer = nil
    dropDefault(); dropHint(); dropToasts()
    for _, rec in ipairs(Q.themes) do close(rec.c and rec.c.el) end
    Q.themes = {}
  end

  -- settings rows for BO7's own settings pages (blackwing_native_pages_post.lua), same shape as the F5 rule rows
  Q.rows = {
    { name = "ZOMBIE COUNTER", dvar = "bw_zcount",
      desc = "Shows the zombies left this round (alive + still to spawn), your HITS and, with TURNED on, who has turned.",
      opts = { { "ON", "1" }, { "OFF", "0" } } },
    { name = "COUNTER TEAM LINE", dvar = "bw_zcount_team",
      desc = "BO3 block: PLAYERS n + COMPUTERS n lines, one TEAM n + m line, or off. A count of 0 is not shown.",
      opts = { { "PLAYERS + COMPUTERS", "split" }, { "ONE TEAM LINE", "one" }, { "OFF", "off" } } },
    { name = "COUNTER STYLE", dvar = "bw_zcount_style",
      desc = "BO3: the BO3 mod's top-right block (ZOMBIES / HITS / TURNED). HUD THEME: a counter by each HUD theme's round number.",
      opts = { { "BO3 (TOP RIGHT)", "bo3" }, { "HUD THEME", "theme" } } },
    { name = "POINT SHARING", dvar = "bw_pointshare",
      desc = "Crouch + hold Use for 1 s: give Essence to the teammate you look at, or drop it for your team to pick up.",
      opts = { { "ON", "1" }, { "OFF", "0" } } },
    { name = "SHARE AMOUNT", dvar = "bw_pointshare_amt",
      desc = "How much Essence one crouch + hold Use gives or drops.",
      opts = { { "500", "500" }, { "1,000", "1000" }, { "2,500", "2500" }, { "5,000", "5000" }, { "10,000", "10000" } } },
    -- 11-29 owner: "Can we have an option for perk icon smaller or bigger." Saved (Kronos store, see Q.perkScale)
    { name = "PERK ICON SIZE", dvar = "bw_perk_scale", default = "100",
      desc = "Size of the perk icons in the bottom row (all perks stay in one centred row; very big icons wrap only if they would run off the screen).",
      opts = Q.perkScaleNames(),
      get = function() return tostring(Q.perkScale()) end,
      set = function(v) Q.setPerkScale(v) end },
    -- 11-30 STARTING ROOM (owner: "get the starting room on each map and then put it in the starting room game mode"):
    -- which of our maps' start rooms BO7's Starting Room mode shows. The dvar is made (and saved in
    -- kronos/blackwing_startroom/settings.json) by mods/blackwing_startroom_mode (zm_blackwing_startroom_mode.gsc);
    -- a pick made before it exists waits in Q.mem and is pushed by pushSaved once a second.
    { name = "STARTING ROOM MAP", dvar = "bw_startroom_pick", default = "blackwing",
      desc = "Starting Room mode (Select Match > Additional Modes): which of our maps' start rooms appears on the host map's start area. Applies from the next match.",
      opts = { { "BLACKWING STATION", "blackwing" }, { "MUSTAFAR", "mustafar" }, { "HARVEST FEAST", "harvest" },
        { "THE GIANT", "giant" }, { "RANDOM", "random" }, { "OFF", "off" } },
      get = function()
        local k = "bw_startroom_pick"
        if Q.mem[k] ~= nil and Q.mem[k] ~= Q.pushed[k] then return Q.mem[k] end
        return rawDvar(k) or Q.mem[k] or "blackwing"
      end,
      set = function(v)
        local s = tostring(v or "")
        if s == "" then return end
        Q.mem.bw_startroom_pick = s
        if writeDvar("bw_startroom_pick", s) then Q.pushed.bw_startroom_pick = s end
        log("settings: starting room map " .. s)
      end },
  }

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    pcall(K.onRequire, function() if Q.alive then pcall(startTimer) end end)
  end
  pcall(startTimer)
  log("loaded (zombie counter + point share prompts)")
end
