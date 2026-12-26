-- Our own maps (tools/bo3_own_map.py): the loading picture of each map, and the mark which maps have their pictures in this mod.
-- Made from tools/own_map_loading_template.lua by own_map_pictures.loading_lua(). Goes with lua/blackwing_native_modes_post.lua:
-- the menu writes the lobby handoff bwown=<map>, the picture is bw_own_<map>_loading.
do
  local mine = {
    ["zm_factory"] = true, ["zm_harvest_feast"] = true, ["zm_prototype"] = true, ["zm_theater"] = true, ["zm_battlefront_outbreak"] = true, ["zm_battlefront_mustafar"] = true, ["zm_yule_market"] = true, ["zm_ttcc_full_map"] = true
  }
  local all = rawget(_G, "BLACKWING_OWN_MAPS")
  if type(all) ~= "table" then all = {}; rawset(_G, "BLACKWING_OWN_MAPS", all) end
  for name, on in pairs(mine) do if on then all[name] = true end end   -- several mods can add their maps

  if rawget(_G, "BW_OWN_MAP_LOADING") ~= nil then return end            -- one watcher is enough for all of them
  local clua, engine, lui = rawget(_G, "CLUA"), rawget(_G, "Engine"), rawget(_G, "LUI")
  if type(clua) ~= "table" or type(clua.PushXHash) ~= "function" or type(clua.PushXHashAsset) ~= "function"
    or type(engine) ~= "table" or type(lui) ~= "table" then return end
  local state = {}
  rawset(_G, "BW_OWN_MAP_LOADING", state)

  local function member(owner, name)
    if owner == nil then return nil end
    local ok, v = pcall(function() return owner[name] end)
    if ok and v ~= nil then return v end
    ok, v = pcall(function() return owner[clua.PushXHash(name)] end)
    if ok then return v end
  end
  local function call(owner, name, ...)
    local f = member(owner, name)
    if type(f) ~= "function" then error("missing " .. name, 0) end
    return f(owner, ...)
  end
  local function dvar(name)
    local f = member(rawget(_G, "Dvar"), "0x254084d7ca2317bb") or member(rawget(_G, "Dvar"), "GetDvarString")
    if type(f) ~= "function" or type(clua.PushXHashDvar) ~= "function" then return nil end
    local ok, v = pcall(f, clua.PushXHashDvar(name))
    if ok and type(v) == "string" then return v end
  end
  local function in_frontend()
    local f = member(engine, "InFrontend") or member(engine, "0x112586a3f4fb490e")
    if type(f) ~= "function" then return nil end
    local ok, v = pcall(f)
    if ok and type(v) == "boolean" then return v end
  end
  local function picked()                                               -- the map that starts now, nil = none of ours
    if in_frontend() ~= false then return nil end
    local name = string.match(";" .. (dvar("kronos_bo6_var") or ""), ";bwown=([^;]*)")
    if name and all[name] == true then return name end
  end
  local function screen()
    local name = picked()
    if not name then return nil end
    local cls = member(lui, "LoadingScreenManager")
    local inst = member(cls, "0x862bc1029dcfe464")
    if type(inst) ~= "function" then return nil end
    local ok, mgr = pcall(inst)
    if not ok or mgr == nil then return nil end
    local w = member(mgr, "_loadingScreen")
    local v = member(w, "0x4bb93bee689a4d0e")
    if w ~= nil and v ~= nil then return w, v, name end
  end
  local function clear()
    local img = state.image
    state.image = nil; state.screen = nil; state.map = nil
    if img ~= nil then pcall(call, img, "closeTree") end
  end
  local function attach(widget, video, name)
    local new = member(member(lui, "UIImage"), "new")
    local reg = rawget(_G, "RegisterMaterial")
    if type(new) ~= "function" or type(reg) ~= "function" then return end
    local mat = reg(clua.PushXHashAsset("bw_own_" .. name .. "_loading"))
    if mat == nil then return end
    local img = new()
    call(img, "SetAnchorsAndPosition", 0, 0, 0, 0, 0, 0, 0, 0)
    pcall(call, img, "SetHandleMouse", false)
    call(img, "setImage", mat, 0)
    call(img, "SetAlpha", 1, 0)
    -- 12-06 owner "remove Ashes of the Damned on the Kino screen": ON TOP of the whole loading screen (covers BO7's
    -- map title and "ROUND-BASED ZOMBIES"; our picture has its own title), as blackwing_sr_art_post.lua v1.1 does.
    -- dvar bw_own_load_under 1 or a failed addElement = the old place just above the movie
    -- 12-06 16:03 the first match start with "on top" died at the loading screen (log stops before the match
    -- scripts): on top is now OFF unless dvar bw_own_load_ontop is 1
    if dvar("bw_own_load_ontop") ~= "1" or not pcall(call, widget, "addElement", img) then
      call(img, "addElementAfter", video)
    end
    state.image = img; state.screen = widget; state.map = name
  end
  local function tick()
    local w, v, name = screen()
    if state.screen ~= w or state.map ~= name then
      clear()
      if w ~= nil then pcall(attach, w, v, name) end
    end
  end
  local function loop()
    pcall(tick)
    local anim = call(state.host, "Wait", 100)
    if anim then anim.onComplete = function() pcall(loop) end end
  end
  pcall(function()
    local root = member(lui, "GetRoot")()
    state.host = member(member(lui, "UIElement"), "new")()
    pcall(call, state.host, "SetHandleMouse", false)
    call(root, "addElement", state.host)
    loop()
  end)
end
