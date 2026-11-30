-- Blackwing Station: TEST MODE, Lua side (mods/blackwing_menu) v1.0, 11-29. Owner: "lots of points and God mode on
-- by default" while we test. The work is done by scripts/zm_blackwing_testmode.gsc; this file only
--   1. draws a red "TEST MODE" tag at the top of the screen in a match while the GSC says it is on (dvar
--      bw_tm_active 1), so nobody ships it on by accident;
--   2. writes the GSC's lines to cod25\poi_reg.log: "k1 mod: blackwing testmode: ..." (ring buffer bw_tm_msg_seq +
--      bw_tm_msg_<seq % 16>);
--   3. publishes BLACKWING_TESTMODE.rows for BO7's Settings page (blackwing_native_pages_post.lua reads it lazily),
--      same { name, dvar, desc, opts } shape as BLACKWING_QOL.rows.
-- Switch: tools\testmode_switch.py on|off|status (store file kronos\blackwing_testmode\settings.json), or dvar
-- bw_testmode 1 / 0 (the Settings row). Release: tools\release_check.py warns while the store file is there.
-- Locals only; BLACKWING_TESTMODE is this file's own shared table (rawset).
do
  local G = _G
  local old = rawget(G, "BLACKWING_TESTMODE")
  if type(old) == "table" then
    old.alive = false
    if type(old.drop) == "function" then pcall(old.drop) end
  end
  local TM = { alive = true, version = "1.0", lastSeq = nil, shown = false }
  rawset(G, "BLACKWING_TESTMODE", TM)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing testmode: " .. tostring(s)) end
  end

  local function field(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok and v ~= nil then return v end
    if type(hashName) == "function" and type(k) == "string" then
      ok, v = pcall(function() return t[hashName(k)] end)
      if ok then return v end
    end
    return nil
  end

  local function getDvar(name, def)
    local key = name
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then key = h end
    end
    local f = field(rawget(G, "Dvar"), "GetDvarString") or field(rawget(G, "Dvar"), "0x254084d7ca2317bb")
    if type(f) == "function" then
      local ok, v = pcall(f, key)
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

  local function newElem(kind)
    local L = rawget(G, "LUI")
    local cls = field(L, kind)
    if type(cls) ~= "table" or type(cls.new) ~= "function" then error("no LUI " .. tostring(kind), 0) end
    return cls.new()
  end

  local function newText()
    local L = rawget(G, "LUI")
    local cls = type(L) == "table" and (rawget(L, "UIStyledText") or field(L, "UIStyledText") or field(L, "UIText"))
    if type(cls) ~= "table" or type(cls.new) ~= "function" then error("no LUI text widget", 0) end
    return cls.new()
  end

  local function passive(e)
    pcall(function() e:SetHandleMouse(false) end)
    pcall(function() e:setFocusable(false) end)
  end

  local function font()
    local f = rawget(G, "FONT_HANDLE")
    return field(f, "PrimaryBold") or field(f, "TertiaryMedium") or field(f, "SecondaryRegular")
  end

  local function box(e, l, r, t, b) e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b) end

  -- ------------------------------------------------------------------ the tag: top centre, red plate, white text
  local W, H = 300, 30
  local function buildTag(scr)
    local el = newElem("UIElement")
    passive(el)
    pcall(function() el:setPriority(950) end)
    el:SetAnchorsAndPosition(0.5, 0.5, 0, 1, -W / 2, W / 2, 6, 6 + H)
    scr:addElement(el)
    local plate = newElem("UIImage")
    box(plate, 0, W, 0, H)
    pcall(function() plate:SetRGB(C(0.55, 0.04, 0.04), 0) end)
    pcall(function() plate:SetAlpha(0.8, 0) end)
    el:addElement(plate)
    local txt = newText()
    box(txt, 0, W, 5, H - 3)
    local f = font()
    if f then pcall(function() txt:SetFont(f) end) end
    pcall(function() txt:SetFontSize(20) end)
    pcall(function() txt:SetAlignment(1) end)
    pcall(function() txt:SetRGB(C(1, 1, 1), 0) end)
    el:addElement(txt)
    return { el = el, txt = txt, root = scr, str = nil }
  end

  local function dropTag()
    if TM.tag then close(TM.tag.el) end
    TM.tag = nil
  end

  local function showTag(scr, s)
    if not TM.tag or TM.tag.root ~= scr or not attached(TM.tag.el) then
      dropTag()
      local ok, t = pcall(buildTag, scr)
      if ok and t then
        TM.tag = t
        log("tag: TEST MODE shown on screen")
      elseif TM.lastErr ~= tostring(t) then
        TM.lastErr = tostring(t)
        log("tag: build err " .. tostring(t))
        return
      else
        return
      end
    end
    if TM.tag.str ~= s then
      TM.tag.str = s
      pcall(function() TM.tag.txt:setText(s) end)
    end
  end

  -- ------------------------------------------------------------------ GSC lines -> poi_reg.log
  local function drain()
    local latest = tonumber(getDvar("bw_tm_msg_seq", "0")) or 0
    if TM.lastSeq == nil or latest < TM.lastSeq then TM.lastSeq = math.max(0, latest - 16) end
    if latest - TM.lastSeq > 16 then TM.lastSeq = latest - 16 end
    while TM.lastSeq < latest do
      TM.lastSeq = TM.lastSeq + 1
      local raw = getDvar("bw_tm_msg_" .. tostring(TM.lastSeq % 16), "")
      local seq, msg = string.match(raw, "^(%d+)|(.+)$")
      if tonumber(seq) == TM.lastSeq and msg then log("gsc: " .. msg) end
    end
  end

  local function tick()
    if not inMatch() then
      if TM.tag then dropTag() end
      TM.lastSeq = nil
      return
    end
    pcall(drain)
    local scr = getScreen()
    if getDvar("bw_tm_active", "0") == "1" and scr then
      showTag(scr, "TEST MODE  -  GOD + " .. getDvar("bw_test_points", "500000") .. " PTS")
      if not TM.shown then TM.shown = true; log("in match: test mode ON (bw_tm_active 1)") end
    else
      if TM.tag then dropTag(); log("tag: removed (test mode off)") end
      TM.shown = false
    end
  end

  local function startTimer()
    if not TM.alive then return end
    local scr = getScreen()
    if not scr then return end
    if TM.timer then
      if attached(TM.timer) then
        local ok, par = pcall(function() return TM.timer:getParent() end)
        if ok and par == scr then return end
      end
      close(TM.timer)
      TM.timer = nil
    end
    pcall(function()
      local t = newElem("UIElement")
      passive(t)
      scr:addElement(t)
      TM.timer = t
      local lastErr
      local function loop()
        if not TM.alive or TM.timer ~= t then return end
        local ok, err = pcall(tick)
        if not ok and tostring(err) ~= lastErr then lastErr = tostring(err); log("tick err " .. lastErr) end
        local okw, anim = pcall(function() return t:Wait(250) end)
        if okw and anim then anim.onComplete = function() pcall(loop) end else TM.timer = nil end
      end
      loop()
    end)
  end

  TM.drop = function() close(TM.timer); TM.timer = nil; dropTag() end

  -- rows for BO7's own Settings page (blackwing_native_pages_post.lua), first option = shown while the dvar is unset
  TM.rows = {
    { name = "TEST MODE", dvar = "bw_testmode",
      desc = "Testing only: god mode for every player + lots of points (topped up). AUTO = follow the switch file "
        .. "(tools\\testmode_switch.py on|off). A red TEST MODE tag shows in the match while it is on. OFF for a release.",
      opts = { { "AUTO (SWITCH FILE)", "-1" }, { "ON", "1" }, { "OFF", "0" } } },
    { name = "TEST POINTS", dvar = "bw_test_points",
      desc = "Points each player gets in test mode; topped back up when he drops below a fifth of it.",
      opts = { { "500,000", "500000" }, { "1,000,000", "1000000" }, { "250,000", "250000" }, { "100,000", "100000" },
        { "50,000", "50000" } } },
  }

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    pcall(K.onRequire, function() if TM.alive then pcall(startTimer) end end)
  end
  pcall(startTimer)
  log("v" .. TM.version .. " loaded (bw_testmode '" .. getDvar("bw_testmode", "") .. "', bw_tm_active "
    .. getDvar("bw_tm_active", "0") .. ")")
end
