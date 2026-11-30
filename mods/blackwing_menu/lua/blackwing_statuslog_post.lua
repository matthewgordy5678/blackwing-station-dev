-- Blackwing Station: STATUS LOG (11-29).
-- The maker GSC scripts (gums, enemies, Star Wars zombies, relics, EE runner, mode maker, bot brain, sounds, computers,
-- hero assault, BF modes) report only through dvars, and the main session can only read cod25\poi_reg.log.
-- Every 2 s (lobby and match) this file reads the dvars in S.dvars and writes each one into the log when its value
-- changes:   blackwing status: <dvar> = <value>
-- Empty / missing / unchanged values are skipped; a line is cut at S.maxLen chars; at most S.maxLines lines per Lua
-- session (the Lua state is rebuilt at map load, so the lobby and each match get their own budget) and at most
-- S.perDvar lines per dvar (a chatty dvar cannot eat the whole budget).
-- Same reading as blackwing_operators_post.lua (Dvar.GetDvarString through xhashdvar, KRONOS.log); the hero dvars
-- (bw_hero_status / bw_hero_arms_status / bw_hero_import) are already logged there as "hero gsc: ...", so not here.
-- Locals only: BLACKWING_STATUSLOG is this file's one table. Other files may add names: BLACKWING_STATUSLOG.add("bw_x").
do
  local G = _G
  local old = rawget(G, "BLACKWING_STATUSLOG")
  if type(old) == "table" and old.alive then
    old.alive = false
    if old.timer then pcall(function() old.timer:closeTree() end) end
  end
  local S = {
    alive = true,
    everyMs = 2000,
    maxLen = 300,
    maxLines = 400,
    perDvar = 60,
    -- data: every status / debug dvar the maker GSCs set (gsc_src\zm_blackwing_*.gsc, grepped 11-29)
    dvars = {
      "bw_gum_gsc", "bw_gum_state", "bw_gum_dbg", "bw_gum_list",             -- zm_blackwing_gums.gsc
      "bw_en_gsc", "bw_en_dbg",                                              -- zm_blackwing_enemies.gsc
      "bw_swz_dbg", "bw_sw_zombies", "bw_sw_zombies_pct",                    -- Star Wars zombies (in enemies.gsc)
      "bw_rm_gsc", "bw_rm_status", "bw_rm_dbg",                              -- zm_blackwing_relics.gsc
      "bw_ee_gsc", "bw_ee_state", "bw_ee_dbg", "bw_ee_boss", "bw_ee_skip",   -- zm_blackwing_ee_runner.gsc
      "bw_mm_gsc", "bw_mm_dbg", "bw_mm_active", "bw_mm_prev",                -- zm_blackwing_modemaker.gsc
      "bw_bb_gsc", "bw_bb_dbg", "bw_bb_warn", "bw_bb_looks_gsc", "bw_bb_spawn_gsc", -- zm_blackwing_botbrain.gsc
      "geo_imp_mustafar_dbg", "geo_imp_naboo_temple_dbg", "geo_port_dbg", -- map import packs
      "geo_vis_mustafar_m_lf_st", "geo_vis_mustafar_m_lf_dbg", -- visible walls layer
      "bw_startroom_st", "bw_startroom_key", "geo_imp_startroom_st", "geo_imp_startroom_dbg", -- Starting Room maps (11-30)
      "geo_imp_swbf_tan1_lf_st", "geo_imp_swbf_tan1_lf_dbg", "geo_imp_swbf_mus1_lf_st", "geo_imp_swbf_mus1_lf_dbg", "geo_imp_swbf_dea1_lf_st", "geo_imp_swbf_dea1_lf_dbg", -- swbf levels
      "geo_imp_imp_giant_fb_lf_st", "geo_imp_imp_giant_fb_lf_dbg", "geo_imp_imp_harvest_lf_st", "geo_imp_imp_harvest_lf_dbg", -- giant + harvest (imp_ keys)
      "geo_imp_mustafar_st", "geo_imp_naboo_temple_st", "geo_imp_mustafar_lf_st", "geo_imp_mustafar_lf_dbg", "geo_imp_mustafar_m_lf_st", "geo_imp_mustafar_m_lf_dbg", "geo_imp_tantive_lf_st", "geo_imp_tantive_lf_dbg", "geo_imp_tantive_st", "geo_imp_tantive_dbg", "geo_imp_harvest_lf_st", "geo_imp_harvest_lf_dbg", "geo_imp_blackwing_lf_st", "geo_imp_blackwing_lf_dbg", "geo_imp_giant_lf_st", "geo_imp_giant_lf_dbg", "geo_imp_giant_fb_lf_st", "geo_imp_giant_fb_lf_dbg",                    -- import pack self-test summaries
      "bw_snd_gsc", "bw_snd_last",                                           -- zm_blackwing_sounds.gsc
      "bw_comp_count", "bw_comp_dbg",                                        -- zm_blackwing_computers.gsc
      "bw_ha_gsc", "bw_ha_dbg",                                              -- zm_blackwing_heroassault.gsc
      "bw_bfm_gsc", "bw_bfm_dbg",                                            -- zm_blackwing_bf_modes.gsc
    },
    last = (type(old) == "table" and type(old.last) == "table") and old.last or {},
    perN = (type(old) == "table" and type(old.perN) == "table") and old.perN or {},
    n = (type(old) == "table" and tonumber(old.n)) or 0,
  }
  rawset(G, "BLACKWING_STATUSLOG", S)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing status: " .. tostring(s)) end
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

  local function dvarKey(name)
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then return h end
    end
    return name
  end

  local function getDvar(name)
    local f = field(rawget(G, "Dvar"), "GetDvarString") or field(rawget(G, "Dvar"), "0x254084d7ca2317bb")
    if type(f) ~= "function" then return "" end
    local ok, v = pcall(f, dvarKey(name))
    if ok and v ~= nil then return tostring(v) end
    return ""
  end

  S.add = function(name)
    if type(name) ~= "string" or name == "" then return end
    for _, d in ipairs(S.dvars) do if d == name then return end end
    S.dvars[#S.dvars + 1] = name
  end

  local function scan()
    if S.n >= S.maxLines then return end
    for _, name in ipairs(S.dvars) do
      local v = getDvar(name)
      if v ~= "" and v ~= S.last[name] then
        S.last[name] = v
        local pn = S.perN[name] or 0
        if pn < S.perDvar then
          S.perN[name] = pn + 1
          S.n = S.n + 1
          local line = name .. " = " .. (v:gsub("[%c]", " "))
          if #line > S.maxLen then line = line:sub(1, S.maxLen - 3) .. "..." end
          if pn + 1 == S.perDvar then line = line .. "  [last line for this dvar]" end
          log(line)
          if S.n >= S.maxLines then log("line budget used up (" .. S.maxLines .. "), no more status lines this session"); return end
        end
      end
    end
  end
  S.scan = scan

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
    if ok then return e end
    return nil
  end

  local function attached(e)
    if e == nil then return false end
    local ok, p = pcall(function() return e:getParent() end)
    return ok and p ~= nil
  end

  local function startTimer()
    if not S.alive then return end
    if S.timer then
      if attached(S.timer) then return end
      pcall(function() S.timer:closeTree() end)
      S.timer = nil
    end
    local scr = getScreen()
    if not scr then return end
    pcall(function()
      local t = LUI.UIElement.new()
      pcall(function() t:SetHandleMouse(false) end)
      scr:addElement(t)
      S.timer = t
      local function loop()
        if not S.alive or S.timer ~= t then return end
        pcall(scan)
        local okw, anim = pcall(function() return t:Wait(S.everyMs) end)
        if okw and anim then anim.onComplete = loop else S.timer = nil end
      end
      loop()
    end)
  end
  S.start = startTimer

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    K.onRequire(function() if S.alive then pcall(startTimer) end end)
  end
  pcall(startTimer)
  log("loaded (" .. #S.dvars .. " status dvars every " .. math.floor(S.everyMs / 1000) .. " s, max " .. S.maxLines .. " lines)")
end
