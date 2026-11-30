-- Blackwing Station: Outbreak — Custom BO3 Artwork Loading Screen (BO7 Kronos)
-- Uses the verified LoadingScreenManager hook from Blackwater Lake to show your real BO3 loadingimage.png.
do
  if rawget(_G, "BW_STATION_LOADING") ~= nil then return end
  local clua, engine, lui = rawget(_G, "CLUA"), rawget(_G, "Engine"), rawget(_G, "LUI")
  if type(clua) ~= "table" or type(clua.PushXHash) ~= "function" or type(clua.PushXHashAsset) ~= "function"
    or type(engine) ~= "table" or type(lui) ~= "table" then return end
  local state = {}
  rawset(_G, "BW_STATION_LOADING", state)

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
  local function is_active()
    if in_frontend() ~= false then return false end
    local l = rawget(_G, "LUMEN_ZM_LOCAL_START")
    local req = type(l) == "table" and rawget(l, "request") or nil
    if type(req) == "table" and req.blackwing_station == true then return true end
    return dvar("bw_station_active") == "1"
  end
  local function screen()
    if not is_active() then return nil end
    local cls = member(lui, "LoadingScreenManager")
    local inst = member(cls, "0x862bc1029dcfe464")
    if type(inst) ~= "function" then return nil end
    local ok, mgr = pcall(inst)
    if not ok or mgr == nil then return nil end
    local w = member(mgr, "_loadingScreen")
    local v = member(w, "0x4bb93bee689a4d0e")
    if w ~= nil and v ~= nil then return w, v end
  end
  local function clear()
    local img = state.image
    state.image = nil; state.screen = nil
    if img ~= nil then pcall(call, img, "closeTree") end
  end
  local function attach(widget, video)
    local new = member(member(lui, "UIImage"), "new")
    local reg = rawget(_G, "RegisterMaterial")
    if type(new) ~= "function" or type(reg) ~= "function" then return end
    local mat = reg(clua.PushXHashAsset("blackwing_station_loading"))
    if mat == nil then return end
    local img = new()
    call(img, "SetAnchorsAndPosition", 0, 0, 0, 0, 0, 0, 0, 0)
    pcall(call, img, "SetHandleMouse", false)
    call(img, "setImage", mat, 0)
    call(img, "SetAlpha", 1, 0)
    call(img, "addElementAfter", video)
    state.image = img; state.screen = widget
  end
  local function tick()
    local w, v = screen()
    if state.screen ~= w then
      clear()
      if w ~= nil then pcall(attach, w, v) end
    end
    local anim = call(state.host, "Wait", 100)
    if anim then anim.onComplete = function() pcall(tick) end end
  end
  pcall(function()
    local root = member(lui, "GetRoot")()
    state.host = member(member(lui, "UIElement"), "new")()
    pcall(call, state.host, "SetHandleMouse", false)
    call(root, "addElement", state.host)
    tick()
  end)
end
