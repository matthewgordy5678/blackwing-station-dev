-- bw_own_nacht_map_post.lua (Claude 2, 2026-12-22): Nacht der Untoten starts on its OWN map (zm_bw_nacht), no longer high above Ashes.
-- Stock Mod Zones puts the map into the game's map table. BO7's rows only know BO7's maps, so our Nacht row still starts as Ashes'
-- Standard row (58) and this file changes the map name in that ONE request before Kronos runs its steps. It is the way the
-- December tests used (12-10 00:30: Kronos ran every step with our name).
--   * only when our own Nacht row was pressed (the menu writes bwown=zm_prototype into kronos_bo6_var just before); Ashes itself and all other rows stay as they are
--   * dvar bw_nacht_own 0 = the row is left alone (Ashes). While this mod is in, the Nacht packs belong to zm_bw_nacht only, so that start shows no Nacht
--   * Kronos's own list is never changed (a copy is used). Log lines: poi_reg.log "k1 mod: bw_own_nacht_map: ..."
-- NOT PLAYED IN BO7 YET.
do
  local G = _G
  local C = rawget(G, "CLUA")
  local hash = type(C) == "table" and C.PushXHash
  if type(hash) ~= "function" then return end
  local MAP, FROM = "zm_bw_nacht", "zm_sat_firefly"
  local ROWS = { [58] = true, [24] = true, [223] = true }        -- Ashes, Standard, solo and squad
  local A = { installed = false }

  local function log(m)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "bw_own_nacht_map: " .. tostring(m)) end
  end
  local function slot(t, s)
    if type(t) ~= "table" then return nil end
    local v = rawget(t, s); if v ~= nil then return v end
    local ok, k = pcall(hash, s); if ok and k ~= nil then return rawget(t, k) end
    return nil
  end
  local function dvar_text(name)
    local get = slot(rawget(G, "Dvar"), "0x254084d7ca2317bb") or slot(rawget(G, "Dvar"), "GetDvarString")
    local push = C.PushXHashDvar
    if type(get) ~= "function" or type(push) ~= "function" then return nil end
    local ok, v = pcall(function() return get(push(name)) end)
    if ok and type(v) == "string" then return v end
    return nil
  end

  local function change(req)
    if type(req) ~= "table" or type(req.record) ~= "table" or type(req.steps) ~= "table" or req.resume then return end
    if not ROWS[req.id] or req.record.map ~= FROM or req.record.poi ~= nil then return end
    if not string.find(";" .. (dvar_text("kronos_bo6_var") or "") .. ";", ";bwown=zm_prototype;", 1, true) then return end
    if dvar_text("bw_nacht_own") == "0" then log("switched off (bw_nacht_own 0): the start is not changed"); return end
    local name_at, type_at, has
    for i, s in ipairs(req.steps) do
      if type(s) == "table" then
        if s.command == "ui_mapname " .. FROM then name_at = i end
        if s.kind == "gametype" then type_at = i end
        if s.kind == "party_map" then has = true end
      end
    end
    -- all or nothing: with an unknown list of steps Nacht starts the old way
    if not type_at or not (name_at or has) then log("start steps not known (map " .. tostring(name_at) .. ", game type " .. tostring(type_at) .. "): the start is not changed"); return end
    local rec = {}
    for k, v in pairs(req.record) do rec[k] = v end
    rec.map = MAP
    req.record = rec
    if name_at then                                             -- a squad has the party_map step in its place
      local s = {}
      for k, v in pairs(req.steps[name_at]) do s[k] = v end
      s.command = "ui_mapname " .. MAP
      req.steps[name_at] = s
    end
    if not has then table.insert(req.steps, type_at + 1, { kind = "party_map", delay = 1500 }) end
    log("row " .. tostring(req.id) .. ": Nacht starts on its own map " .. MAP .. " (steps " .. #req.steps .. ", party_map " .. (has and "was there" or "added") .. ")")
  end

  local function install()
    if A.installed then return true end
    local state = rawget(G, "LUMEN_ZM_LOCAL_START")
    if type(state) ~= "table" then return false end
    local mt = getmetatable(state)
    if mt ~= nil and type(mt) ~= "table" then log("local start is locked: not installed"); return false end
    mt = mt or {}
    local prev = mt.__newindex
    mt.__newindex = function(t, k, v)
      if k == "request" then
        local ok, why = pcall(change, v)
        if not ok then log("error: " .. tostring(why)) end
      end
      if type(prev) == "function" then return prev(t, k, v) elseif type(prev) == "table" then prev[k] = v else rawset(t, k, v) end
    end
    setmetatable(state, mt)
    A.installed = true
    log("ready: our Nacht row starts " .. MAP)
    return true
  end
  A.change = change
  rawset(G, "BW_OWN_NACHT_MAP", A)
  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    pcall(K.onRequire, function() if not A.installed then pcall(install) end end)
  end
  pcall(install)
end
