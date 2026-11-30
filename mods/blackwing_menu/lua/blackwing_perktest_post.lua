-- Blackwing Station: PERK SWEEP, Lua side (mods/blackwing_menu) v1.0, main pc helper 11-29.
-- The sweep itself is scripts/zm_blackwing_perktest.gsc. This file only:
--   1. writes every GSC line to cod25\poi_reg.log as "k1 mod: perktest: <line>" (ring buffer bw_pt_msg_seq +
--      bw_pt_msg_<n % 64>, read every 100 ms in a match);
--   2. switches the sweep on from the no-click trigger file lua\blackwing_perktest_on_post.lua (made / removed by
--      blackwing_bo7_prototype\tools\perktest_switch.py): it sets BLACKWING_PERKTEST_ON = "1" (full) or "2" (quick) and
--      this file keeps setting dvar bw_perktest to that value until it reads back. The store file
--      kronos\blackwing_perktest\settings.json (values.run) switches the GSC on by itself when the dvar cannot be made.
-- Report: py -3 blackwing_bo7_prototype\tools\perktest_report.py
-- Locals only; BLACKWING_PERKTEST is this file's own shared table (reload guard).
do
  local G = _G
  local old = rawget(G, "BLACKWING_PERKTEST")
  if type(old) == "table" then
    old.alive = false
    if type(old.drop) == "function" then pcall(old.drop) end
  end
  local PT = { alive = true, version = "1.0", ms = 0, lastSeq = nil, setTries = 0, setOk = false }
  rawset(G, "BLACKWING_PERKTEST", PT)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "perktest: " .. tostring(s)) end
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
  local function dkey(name)
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then return h end
    end
    return name
  end
  local function getDvar(name, def)
    local D = rawget(G, "Dvar")
    local f = field(D, "GetDvarString") or field(D, "0x254084d7ca2317bb")
    if type(f) == "function" then
      local ok, v = pcall(f, dkey(name))
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
      ok, v = pcall(f, name)
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    end
    return def
  end
  local function execNow(cmd)
    local f = field(rawget(G, "Engine"), "ExecNow") or field(rawget(G, "Engine"), "0xeb81a5136c5503e4")
    if type(f) == "function" then return pcall(f, cmd, 0) end
    return false
  end
  local function setDvar(name, val)
    local s = tostring(val)
    local f = field(rawget(G, "Dvar"), "SetDvarString")
    if type(f) == "function" then
      pcall(f, dkey(name), s)
      if getDvar(name, nil) ~= s then pcall(f, name, s) end
    end
    if getDvar(name, nil) ~= s then execNow("set " .. name .. " \"" .. s .. "\"") end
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
  local function close(e) if e ~= nil then pcall(function() e:closeTree() end) end end

  -- the trigger file's mode: "1" full, "2" quick (true = full)
  local function wanted()
    local v = rawget(G, "BLACKWING_PERKTEST_ON")
    if v == true then return "1" end
    if v == "1" or v == "2" then return v end
    if v == 1 or v == 2 then return tostring(v) end
    return nil
  end

  local function switchOn()
    local w = wanted()
    if not w or PT.setOk then return end
    if getDvar("bw_perktest", "") == w then
      PT.setOk = true
      log("switched on by the trigger file: bw_perktest = " .. w .. (w == "2" and " (QUICK)" or " (FULL)"))
      return
    end
    if PT.setTries < 40 then
      PT.setTries = PT.setTries + 1
      setDvar("bw_perktest", w)
      if PT.setTries == 1 or PT.setTries == 40 then
        log("trigger file wants bw_perktest " .. w .. ": dvar now '" .. tostring(getDvar("bw_perktest", "")) .. "' (try "
          .. PT.setTries .. "; the store file kronos\\blackwing_perktest\\settings.json is the fallback)")
      end
    end
  end

  local function drain()
    local latest = tonumber(getDvar("bw_pt_msg_seq", "0")) or 0
    if PT.lastSeq == nil or latest < PT.lastSeq then PT.lastSeq = math.max(0, latest - 64) end
    if latest - PT.lastSeq > 64 then
      log("(lost " .. (latest - PT.lastSeq - 64) .. " GSC lines: ring buffer overrun; see blackwing_perktest_out\\results.json)")
      PT.lastSeq = latest - 64
    end
    while PT.lastSeq < latest do
      PT.lastSeq = PT.lastSeq + 1
      local raw = getDvar("bw_pt_msg_" .. tostring(PT.lastSeq % 64), "")
      local seq, msg = string.match(raw, "^(%d+)|(.+)$")
      if tonumber(seq) == PT.lastSeq and msg then log(msg) end
    end
  end

  local function tick()
    PT.ms = PT.ms + 100
    if PT.ms % 500 == 0 then pcall(switchOn) end
    if inMatch() then pcall(drain) end
  end

  local function startTimer()
    if not PT.alive then return end
    local scr = getScreen()
    if not scr then return end
    if PT.timer then
      if attached(PT.timer) then
        local ok, par = pcall(function() return PT.timer:getParent() end)
        if ok and par == scr then return end
      end
      close(PT.timer)
      PT.timer = nil
    end
    pcall(function()
      local L = rawget(G, "LUI")
      local cls = field(L, "UIElement")
      local t = cls.new()
      pcall(function() t:SetHandleMouse(false) end)
      pcall(function() t:setFocusable(false) end)
      scr:addElement(t)
      PT.timer = t
      local lastErr
      local function loop()
        if not PT.alive or PT.timer ~= t then return end
        local ok, err = pcall(tick)
        if not ok and tostring(err) ~= lastErr then lastErr = tostring(err); log("tick err " .. lastErr) end
        local okw, anim = pcall(function() return t:Wait(100) end)
        if okw and anim then anim.onComplete = function() pcall(loop) end else PT.timer = nil end
      end
      loop()
    end)
  end

  PT.drop = function() close(PT.timer); PT.timer = nil end

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    pcall(K.onRequire, function() if PT.alive then PT.setOk = false; PT.setTries = 0; pcall(startTimer) end end)
  end
  pcall(switchOn)
  pcall(startTimer)
  log("v" .. PT.version .. " loaded (bw_perktest '" .. getDvar("bw_perktest", "") .. "', trigger file "
    .. (wanted() and ("present, mode " .. wanted()) or "absent") .. ")")
end
