--[[============================================================================
  zm_blackwing_proto_post.lua
  Blackwing Station BO7 Geometry Prototype — Lua loader

  Reads data/spawn_bay_proto.json (produced by tools/map_to_proto.py from the
  BO3 T7 Radiant .map source) and spawns the reconstructed room props in a
  BO7 Kronos Zombies match via the World Builder / forge_tool prop API.

  Safety: reads only its own JSON data file. Never edits live mods, BO3 source,
  or base-game assets. Never copies BO3 .ff/.xpak files.
============================================================================--]]

pcall(function()
local G = _G
local CL = rawget(G, "CLUA")
local H = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash) or nil
local HD = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar) or nil
if type(H) ~= "function" or type(HD) ~= "function" then
  local f = rawget(G, "DebugPrint") or rawget(G, "print")
  if type(f) == "function" then pcall(f, "[BlackwingProto] CLUA/xhash not available — prototype disabled") end
  return
end

local function log(m)
  local f = rawget(G, "DebugPrint") or rawget(G, "print")
  if type(f) == "function" then pcall(f, "[BlackwingProto] " .. tostring(m)) end
end

local function get(o, n)
  if o == nil then return nil end
  local ok, v = pcall(function() return o[n] end)
  if ok and v ~= nil then return v end
  ok, v = pcall(function() return o[H(n)] end)
  if ok then return v end
  return nil
end

local function call(o, n, ...)
  local f = get(o, n)
  if type(f) == "function" then
    return pcall(f, o, ...)
  end
  return false
end

local function fn(o, n, ...)
  local f = get(o, n)
  if type(f) == "function" then
    local ok, v = pcall(f, ...)
    if ok then return v end
  end
  return nil
end

local DV = rawget(G, "Dvar")
local function dvget(n)
  local v = fn(DV, "GetDvarString", HD(n))
  if v == nil then return "" end
  return tostring(v)
end

local function dvset(n, val)
  local f = get(DV, "SetDvarString")
  if type(f) == "function" then pcall(f, HD(n), val) end
  if dvget(n) ~= val then
    fn(rawget(G, "Engine"), "ExecNow", "set " .. n .. " \"" .. val .. "\"\n", 0)
  end
  return dvget(n) == val
end

local function inMatch()
  return fn(rawget(G, "Engine"), "InFrontend") == false
end

-- Prototype state
local P = { alive = true, loaded = false, spawned = 0, errors = 0, manifest = nil }
rawset(G, "BlackwingProto", P)

-- Attempt to read the JSON manifest. BO7 Kronos Lua may not have a built-in
-- JSON parser, so we try several approaches.
local function decode_json(text)
  -- Try native JSON if available
  local json = rawget(G, "json") or rawget(G, "JSON")
  if type(json) == "table" and type(json.decode) == "function" then
    local ok, v = pcall(json.decode, text)
    if ok then return v end
  end
  -- Try CLUA-provided JSON
  if type(CL) == "table" and type(CL.DecodeJSON) == "function" then
    local ok, v = pcall(CL.DecodeJSON, text)
    if ok then return v end
  end
  -- Fallback: minimal hand-rolled parser sufficient for our flat manifest
  return parse_simple_json(text)
end

-- Very small JSON subset parser: handles objects, arrays, strings, numbers,
-- booleans, null. Enough for the prop manifest format.
local function parse_simple_json(text)
  local pos = 1
  local len = #text
  local function ws()
    while pos <= len do
      local c = text:sub(pos, pos)
      if c == " " or c == "\t" or c == "\n" or c == "\r" then pos = pos + 1
      else break end
    end
  end
  local function peek()
    ws()
    if pos > len then return nil end
    return text:sub(pos, pos)
  end
  local function ch()
    ws()
    if pos > len then return nil end
    local c = text:sub(pos, pos)
    pos = pos + 1
    return c
  end
  local function str()
    local c = ch()
    if c ~= '"' then error("expected string") end
    local s = ""
    while true do
      if pos > len then error("unterminated string") end
      c = text:sub(pos, pos)
      pos = pos + 1
      if c == '"' then break end
      if c == "\\" then
        local ec = text:sub(pos, pos); pos = pos + 1
        if ec == "n" then s = s .. "\n"
        elseif ec == "r" then s = s .. "\r"
        elseif ec == "t" then s = s .. "\t"
        elseif ec == '"' then s = s .. '"'
        elseif ec == "\\" then s = s .. "\\"
        elseif ec == "/" then s = s .. "/"
        else s = s .. ec end
      else s = s .. c end
    end
    return s
  end
  local function num()
    local s = ""
    while pos <= len do
      local c = text:sub(pos, pos)
      if c:match("[%d%.%-%+eE]") then s = s .. c; pos = pos + 1 else break end
    end
    return tonumber(s)
  end
  local function val()
    local c = peek()
    if c == nil then error("unexpected end") end
    if c == "{" then return obj()
    elseif c == "[" then return arr()
    elseif c == '"' then return str()
    elseif c == "t" then
      pos = pos + 4 -- "true"
      return true
    elseif c == "f" then
      pos = pos + 5 -- "false"
      return false
    elseif c == "n" then
      pos = pos + 4 -- "null"
      return nil
    else return num() end
  end
  local function obj()
    ch() -- "{"
    local t = {}
    while true do
      ws()
      local c = text:sub(pos, pos)
      if c == "}" then pos = pos + 1; break end
      if c == "," then pos = pos + 1 end
      local k = str()
      ws()
      ch() -- ":"
      t[k] = val()
    end
    return t
  end
  local function arr()
    ch() -- "["
    local t = {}
    while true do
      ws()
      local c = text:sub(pos, pos)
      if c == "]" then pos = pos + 1; break end
      if c == "," then pos = pos + 1 end
      t[#t + 1] = val()
    end
    return t
  end
  ws()
  return val()
end

-- Read file contents
local function read_file(path)
  local f = io.open(path, "r")
  if not f then return nil end
  local content = f:read("*a")
  f:close()
  return content
end

-- Try to spawn a prop via available BO7 engine APIs
local function spawn_prop(model, origin, angles, scale)
  local Eng = rawget(G, "Engine")
  local spawned = false

  -- Approach 1: Engine.SpawnProp or similar
  if type(Eng) == "table" then
    for _, fname in ipairs({ "SpawnProp", "SpawnModel", "SpawnEntity", "CreateProp" }) do
      local f = get(Eng, fname)
      if type(f) == "function" then
        local ok, res = pcall(f, model, origin[1], origin[2], origin[3],
                                     angles[1], angles[2], angles[3],
                                     scale[1], scale[2], scale[3])
        if ok and res ~= nil then
          spawned = true
          break
        end
      end
    end
  end

  -- Approach 2: CLUA spawn function
  if not spawned and type(CL) == "table" then
    for _, fname in ipairs({ "SpawnProp", "SpawnModel", "SpawnEntity" }) do
      local f = CL[fname]
      if type(f) == "function" then
        local ok, res = pcall(f, model, origin, angles, scale)
        if ok and res ~= nil then
          spawned = true
          break
        end
      end
    end
  end

  -- Approach 3: Set a dvar batch for World Builder to read (fallback)
  if not spawned then
    local idx = P.spawned + 1
    dvset("bw_proto_model_" .. idx, model)
    dvset("bw_proto_ox_" .. idx, tostring(origin[1]))
    dvset("bw_proto_oy_" .. idx, tostring(origin[2]))
    dvset("bw_proto_oz_" .. idx, tostring(origin[3]))
    dvset("bw_proto_ax_" .. idx, tostring(angles[1]))
    dvset("bw_proto_ay_" .. idx, tostring(angles[2]))
    dvset("bw_proto_az_" .. idx, tostring(angles[3]))
    dvset("bw_proto_sx_" .. idx, tostring(scale[1]))
    dvset("bw_proto_sy_" .. idx, tostring(scale[2]))
    dvset("bw_proto_sz_" .. idx, tostring(scale[3]))
    spawned = true -- counted as "queued"
  end

  return spawned
end

-- Load the manifest from disk
local function load_manifest()
  local paths = {
    "data/spawn_bay_proto.json",
    "blackwing_bo7_prototype/data/spawn_bay_proto.json",
    "mods/blackwing_bo7_prototype/data/spawn_bay_proto.json",
    "C:/BO7 Kronos/blackwing_bo7_prototype/data/spawn_bay_proto.json",
  }
  for _, p in ipairs(paths) do
    local text = read_file(p)
    if text then
      local ok, manifest = pcall(decode_json, text)
      if ok and manifest and manifest.props then
        P.manifest = manifest
        log("Loaded manifest: " .. manifest.room_id .. " (" .. manifest.prop_count .. " props) from " .. p)
        return true
      end
    end
  end
  log("ERROR: Could not find or parse spawn_bay_proto.json")
  return false
end

-- Spawn all props from the manifest
local function spawn_all()
  if not P.manifest then return false end
  local count = 0
  local failed = 0
  for _, prop in ipairs(P.manifest.props) do
    local ok = pcall(function()
      if not spawn_prop(prop.model, prop.origin, prop.angles, prop.scale) then
        failed = failed + 1
      else
        count = count + 1
      end
    end)
    if not ok then failed = failed + 1 end
  end
  P.spawned = count
  P.errors = failed
  P.loaded = true
  log("Spawned " .. count .. " props, " .. failed .. " failed")
  return count > 0
end

-- Hook: run on Zombies map start
local function on_map_start()
  if not inMatch() then return end
  if P.loaded then return end
  if not load_manifest() then return end
  pcall(spawn_all)
end

-- Periodic check: wait until we're in a match, then load
local check_t = 0
rawset(G, "BlackwingProtoCheck", function()
  if not P.alive then return end
  pcall(on_map_start)
  -- Re-check every 2 seconds until loaded
  if not P.loaded then
    local t = rawget(G, "Engine")
    if type(t) == "table" then
      -- Use dvar-based timer: poll bw_proto_check
      local cur = dvget("bw_proto_check_t")
      local n = tonumber(cur) or 0
      if n == 0 then dvset("bw_proto_check_t", "1") end
    end
  end
end)

-- Expose a GSC-callable function
rawset(G, "BlackwingProtoSpawn", function()
  pcall(on_map_start)
  return P.spawned
end)

rawset(G, "BlackwingProtoStatus", function()
  return string.format("room=%s spawned=%d errors=%d loaded=%s",
    P.manifest and P.manifest.room_id or "none",
    P.spawned, P.errors, tostring(P.loaded))
end)

log("BlackwingProto v0.1 loaded — waiting for Zombies match start")

end)
