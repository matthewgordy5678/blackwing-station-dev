"""The home-screen script of My operator as text, so it is also inside the programs. Change it here; tests: tests/test_home_operator.py"""
TEXT = r'''-- Blackwing Station: the picked custom operator is also the figure on BO7's home screen and in the lobby.
-- Part of the Blackwing Character Studio (tools/bw_operator_scripts.py).
--
-- How: BO7's menus put every lobby figure on screen through the table ClientCharacter (SetCharacterOperator, then
-- SetCharacterWeapons). After BO7 has set MY figure, this file sets the model of the hero picked on the OPERATORS page
-- on the same figure (SetCharacterModels). Display only: the operator saved in the BO7 loadout is never read back,
-- changed or sent. Other players in the lobby keep their own operator, and so do BO7's operator pages (figures 14-19).
-- Which heroes there are is said by the character packs that are switched on (BLACKWING_OWN_CHARS) and load in the menus
-- (BLACKWING_OWN_CHARS_MENUS). A hero whose pack does not, simply leaves BO7's own operator on the screen.
-- BO7's menus first ask for a model to be loaded (STREAMING.RequestModels) and only then put it on a figure; this file does the
-- same: BO7's own operator stands there until the game says that the hero is loaded. Three ways of naming the model are tried
-- (asset hash: 15 seconds, then text and plain hash). If none works, BO7's own operator stays or comes back, and after two heroes
-- that did not work this file stays quiet. Every answer of the game is in the log ("the game says").
do
  local G = _G
  local old = rawget(G, "BLACKWING_HOME_OPERATOR")
  if type(old) == "table" and type(old.stop) == "function" then pcall(old.stop) end
  local H = { alive = true, version = 5, ms = 0, figures = {}, misses = 0, way = 1, bad = {}, progress = {},
    widgets = setmetatable({}, { __mode = "k" }) }
  rawset(G, "BLACKWING_HOME_OPERATOR", H)

  -- every pack that says "I load in the menus" is one of the new builds, whose bodies have BO7's weapon bone (tag_weapon_right):
  -- the figure holds the gun of the loadout like BO7's own operators. false = no gun, as before version 5
  local GUN = true

  -- the heroes of all character packs that are on; the packs say it while the menu starts, in any order
  local function heroes(body)
    local P, M, n = rawget(G, "BLACKWING_OWN_CHARS"), rawget(G, "BLACKWING_OWN_CHARS_MENUS"), 0
    if type(P) ~= "table" or type(M) ~= "table" then return 0, false end
    local has = false
    for pack, t in pairs(P) do
      if type(t) == "table" and M[pack] then
        for _, m in pairs(t) do
          n = n + 1
          if body ~= nil and m == body then has = true end
        end
      end
    end
    return n, has
  end
  local LAST_LOBBY_FIGURE = 7                       -- FrontEndScene.ClientCharacters: 0-7 lobby, 8-15 pets and pages, 16+ pages
  local WIDGET = "1c1a5bd38e635141"                 -- ClientCharacterWidget, the lobby's own figure widget
  local STEP, LOAD_FOR, STREAM_FOR, TEST_FOR, BLIND_AT, OTHER_FOR = 500, 15000, 25000, 4000, 3000, 2000
  local FN = { operator = "1fb303e5245b1fe2", models = "7fb5c3935c674824", weapons = "b1aea65ace3f1203",
    weaponVisible = "e813bdb5dddf1a24", hasModel = "f6342b7ddeeda5f4", streamed = "6735d43355f4981f",
    loaded = "0a6309027523469f",
    reset = "934f8f26b2045c5f" }
  local OWN_DATA = "e1a0aefb6541e487"               -- CLIENTCHARACTER: the data of my own operator
  local real = {}                                   -- the game's own functions

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)
  local unpackT = rawget(G, "unpack") or table.unpack
  local function pack(...) return { n = select("#", ...), ... } end

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing home operator: " .. tostring(s)) end
  end
  local said = {}
  local function once(key, s) if not said[key] then said[key] = true; log(s) end end

  local keys = {}
  local function KH(hex)
    if keys[hex] ~= nil then return keys[hex] or nil end
    local K, v = rawget(G, "KRONOS"), nil
    if type(K) == "table" and type(K.H) == "function" then
      local ok, r = pcall(K.H, hex)
      if ok then v = r end
    end
    if v == nil and type(hashName) == "function" then
      local ok, r = pcall(hashName, "0x" .. (hex:gsub("^0+", "")))
      if ok then v = r end
    end
    keys[hex] = v ~= nil and v or false
    return v
  end
  local function get(t, k)
    if t == nil or k == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok then return v end
    return nil
  end
  local function named(t, k)
    local v = get(t, k)
    if v == nil and type(hashName) == "function" then
      local ok, h = pcall(hashName, k)
      if ok then v = get(t, h) end
    end
    return v
  end
  local function hexOf(ref)
    local h = tostring(ref):match("#x%x(%x+)")
    return h and (h:gsub("^0+", "")):lower() or nil
  end
  local function same(a, b)
    if a == nil or b == nil then return false end
    return a == b or tostring(a) == tostring(b)
  end

  local function inFrontend()
    local f = named(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    return ok and v ~= false and v ~= nil
  end

  -- the model to show, or nil: only a hero that is picked now and that is in a pack that is on
  local function wanted()
    if not H.alive or H.misses >= 2 then return nil end
    local O = rawget(G, "BLACKWING_OPERATORS")
    local m = type(O) == "table" and O.pickMem
    if type(m) ~= "table" or (tonumber(m.bw_hero) or 0) <= 0 then return nil end
    local body = m.bw_hero_body
    if type(body) == "string" and body ~= "" and not H.bad[body] then
      local _, has = heroes(body)
      if has then return body end
    end
    return nil
  end

  -- BO7's own menu script for "load this": STREAMING.RequestModels(controller, {requesterWidget, modelType, models})
  local REQUEST, IS_LOADED = "d88131525066eff4", "d15960c84aec7c3c"
  local TYPES, TYPE_BODY = "26e1a74c5ae70b51", "4c8bf6f3a54242bc"       -- Enum: streamed model types, the one for bodies

  -- the ways to name a model to the game
  local WAYS = {
    { "asset hash", function(b) if type(hashAsset) == "function" then return hashAsset(b) end end },
    { "text", function(b) return b end },
    { "plain hash", function(b) if type(hashName) == "function" then return hashName(b) end end },
  }
  local function nameOf(body, way)
    local ok, v = pcall(WAYS[way][2], body)
    if ok then return v end
    return nil
  end

  local function controller()
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.ctrl) == "function" then
      local ok, c = pcall(K.ctrl)
      if ok and type(c) == "number" then return c end
    end
    return 0
  end

  -- true / false = the game says whether this body is loaded in the menus; nil = it cannot be asked
  local function isLoaded(name)
    local f, e = get(rawget(G, "Streaming"), KH(IS_LOADED)), get(get(rawget(G, "Enum"), KH(TYPES)), KH(TYPE_BODY))
    if type(f) ~= "function" or e == nil or name == nil then return nil end
    local ok, v = pcall(f, name, e)
    if not ok then once("isLoaded " .. type(name), "asking whether a model is loaded: " .. tostring(v)); return nil end
    return v ~= nil and v ~= false and v ~= 0
  end

  -- asks the game to load the model, in the name of the menu the figure stands in (as BO7 does it), else in our own name
  local function request(idx, name)
    local S = rawget(G, "STREAMING")
    local f = get(S, KH(REQUEST)) or named(S, "RequestModels")
    local kind = named(named(S, "ModelTypes"), "Body")
    if type(f) ~= "function" or kind == nil then once("norequest", "the menus have no RequestModels"); return end
    local menu
    for w in pairs(H.widgets) do
      if get(w, "_characterIndex") == idx and get(w, "_menu") ~= nil then menu = get(w, "_menu") end
    end
    local ok, e = false, "no menu"
    if menu ~= nil then ok, e = pcall(f, controller(), { requesterWidget = menu, modelType = kind, models = { name } }) end
    if not ok then
      local why = tostring(e)
      ok, e = pcall(f, controller(), { menuName = "blackwing_home_operator", requestId = "blackwing_home_operator", modelType = kind, models = { name } })
      once("request2", "request without a menu (" .. why .. ") ok=" .. tostring(ok) .. (ok and "" or " " .. tostring(e)))
    end
    once("request" .. tostring(name), "asked the game to load " .. tostring(name) .. " ok=" .. tostring(ok))
  end

  -- my own operator as BO7 has it (for menu scenes that do not use the lobby's figure widget); asked at most once a second
  local function ownData()
    if H.own and H.ms - H.ownAt < 1000 then return H.own end
    local list, f = {}, get(rawget(G, "CLIENTCHARACTER"), KH(OWN_DATA))
    if type(f) == "function" then
      local sides = named(rawget(G, "OPERATOR"), "SuperFaction")
      for _, side in ipairs({ named(sides, "WEST") or false, named(sides, "EAST") or false }) do
        if side then
          local ok, d = pcall(f, controller(), side)
          if ok and type(d) == "table" then list[#list + 1] = d end
        end
      end
    end
    H.own, H.ownAt = list, H.ms
    return list
  end

  -- is this the figure of the player at this PC?
  local function mine(idx, operator, skin)
    if type(idx) ~= "number" or idx < 0 or idx > LAST_LOBBY_FIGURE or skin == nil then return false end
    local known = false
    for w in pairs(H.widgets) do
      if get(w, "_characterIndex") == idx then
        local d = get(w, "_characterData")
        if type(d) == "table" and same(d.skinRef, skin) and same(d.operatorRef, operator) then
          if d.isMyPlayer == true then return true end
          known = true
        end
      end
    end
    if known then return false end                  -- the lobby says this is somebody else
    for _, d in ipairs(ownData()) do
      if same(d.skinRef, skin) and same(d.operatorRef, operator) then return true end
    end
    return false
  end

  local function call(name, ...)
    if type(real[name]) ~= "function" then return false end
    return pcall(real[name], ...)
  end

  -- BO7's own operator again, with the values BO7 used last
  local function restore(idx, f)
    local on = f.on
    f.body, f.test, f.on = nil, nil, nil
    if not on then return end                       -- it still stands there
    call("operator", unpackT(f.args, 1, f.args.n))
    call("weaponVisible", idx, f.gun ~= false)
  end

  -- this hero does not work: BO7's operator for good; after two such heroes nothing more is tried
  local function giveUp(idx, f, why)
    local body = f.body
    H.bad[body] = true
    H.misses = H.misses + 1
    log("figure " .. idx .. ": " .. body .. " " .. why .. ", BO7's own operator stays (miss " .. H.misses .. ")")
    restore(idx, f)
  end

  -- puts the model on the figure in the way that is due; false = the game does not take the call
  local function put(idx, f)
    f.at, f.has, f.streamed, f.says, f.on = H.ms, false, false, nil, true
    local ok, e = call("models", idx, f.name)
    if not ok then
      log("figure " .. idx .. ": " .. f.body .. " as " .. WAYS[f.way][1] .. ": " .. tostring(e))
      return false
    end
    if not GUN then call("weaponVisible", idx, false) end
    once("show" .. idx .. f.body .. f.way, "figure " .. idx .. " is now " .. f.body .. " as " .. WAYS[f.way][1] .. " " .. tostring(f.name))
    return true
  end

  -- first step of a way: the game loads the model, the figure stays as it is; false = the game has no such way
  local function begin(idx, f)
    f.name, f.at, f.says = nameOf(f.body, f.way), H.ms, nil
    if f.name == nil then return false end
    if f.on then                                    -- the way before did not work: BO7's operator while the next one loads
      local body, way, tried, name = f.body, f.way, f.tried, f.name
      restore(idx, f)
      f.body, f.way, f.tried, f.name = body, way, tried, name
    end
    once("before" .. tostring(f.name), "before the request: loaded " .. tostring(f.name) .. " = " .. tostring(isLoaded(f.name)))
    -- only the right form (asset hash) goes to the game: BO7 sends its whole list again with every request, a name it cannot read
    -- would stay in that list. The other two forms are only asked for.
    if f.way == 1 then request(idx, f.name) end
    if isLoaded(f.name) then return put(idx, f) end
    return true
  end

  local function nextWay(idx, f)
    f.tried = f.tried + 1
    if f.tried >= #WAYS then
      if not f.on and not H.blind then              -- once: on the figure although the game never said "loaded"
        H.blind, f.way, f.tried = true, 1, #WAYS
        f.name = nameOf(f.body, 1)
        if f.name ~= nil and put(idx, f) then return end
      end
      if not f.on or H.bo7Model == nil or H.tested then return giveUp(idx, f, "is not taken by the game") end
      -- once: is it the hero, or does this figure not take any model from a script? BO7's own model for a moment
      H.tested = true
      f.test, f.at = true, H.ms
      call("models", idx, H.bo7Model)
      return
    end
    f.way = f.way % #WAYS + 1
    H.progress[f.body] = { way = f.way, tried = f.tried }
    if not begin(idx, f) then return nextWay(idx, f) end
  end

  local function show(idx, f, body, at)
    local p = H.progress[body]                      -- BO7 can set its operator again in the middle of the tries
    f.on = f.on and true or nil
    f.body, f.way, f.tried = body, p and p.way or H.way, p and p.tried or 0      -- H.way: the way that worked last time
    if not begin(idx, f) then nextWay(idx, f) end
    if at and f.body == body and not f.on then f.at = at end
  end

  -- one look at a figure with a hero
  local function look(idx, f)
    local age, ans = H.ms - f.at, {}
    if f.test then
      if age < TEST_FOR then return end
      local ok, v = call("hasModel", idx, H.bo7Model)
      log("test: BO7's own model set by script on figure " .. idx .. " = " .. (ok and tostring(v) or "error"))
      return giveUp(idx, f, "is not taken by the game")
    end
    if not f.on then                                -- the game is loading it
      local l = isLoaded(f.name)
      if l ~= f.says then
        f.says = l
        log("figure " .. idx .. " after " .. age .. " ms the game says: loaded " .. WAYS[f.way][1] .. "=" .. tostring(l) ..
          (H.bo7Model ~= nil and " BO7's own=" .. tostring(isLoaded(H.bo7Model)) or ""))
      end
      if l or (l == nil and age >= BLIND_AT) then
        if not put(idx, f) then nextWay(idx, f) end
      elseif age >= (f.way == 1 and LOAD_FOR or OTHER_FOR) then
        nextWay(idx, f)
      end
      return
    end
    local has = false
    for i = 1, #WAYS do
      local n = nameOf(f.body, i)
      if n ~= nil then
        local ok, v = call("hasModel", idx, n)
        ans[#ans + 1] = WAYS[i][1] .. "=" .. (ok and tostring(v) or "error")
        if ok and v and v ~= 0 then has = true end
      end
    end
    local okl, l = call("loaded", idx)
    local oks, s = call("streamed", idx)
    ans[#ans + 1] = "loaded=" .. (okl and tostring(l) or "error")
    ans[#ans + 1] = "streamed=" .. (oks and tostring(s) or "error")
    if H.bo7Model ~= nil then
      local ok, v = call("hasModel", idx, H.bo7Model)
      ans[#ans + 1] = "BO7's own=" .. (ok and tostring(v) or "error")
    end
    local says = table.concat(ans, " ")
    if says ~= f.says then
      f.says = says
      H.lines = (H.lines or 0) + 1
      if H.lines <= 120 then log("figure " .. idx .. " after " .. age .. " ms the game says: " .. says) end
    end
    if has then
      if not f.has then f.has = true; H.way = f.way; H.progress[f.body] = { way = f.way, tried = 0 } end
      if oks and s then f.streamed = true
      elseif not f.streamed and age >= STREAM_FOR then giveUp(idx, f, "did not finish loading") end
    elseif f.has then
      f.has, f.at = false, H.ms                     -- it was there and is gone: a new wait
    elseif age >= LOAD_FOR then
      nextWay(idx, f)
    end
  end

  local wrap = {
    operator = function(idx, operator, skin, ...)
      local r = pack(real.operator(idx, operator, skin, ...))
      if H.alive and type(idx) == "number" then
        local args = pack(idx, operator, skin, ...)
        pcall(function(...)
          if not inFrontend() or not mine(idx, operator, skin) then H.figures[idx] = nil; return end
          local before = H.figures[idx]
          local f = { args = args, gun = before and before.gun }
          H.figures[idx] = f
          local body = wanted()
          if body then show(idx, f, body, before and before.body == body and not before.on and before.at or nil) end
        end)
      end
      return unpackT(r, 1, r.n)
    end,
    models = function(idx, ...)
      if type(idx) == "number" then H.figures[idx] = nil end     -- BO7 puts something else there
      return real.models(idx, ...)
    end,
    reset = function(idx, ...)
      if type(idx) == "number" then H.figures[idx] = nil end
      return real.reset(idx, ...)
    end,
    weapons = function(idx, ...)
      local r = pack(real.weapons(idx, ...))
      local f = H.figures[idx]
      if H.alive and f and f.on and not GUN then call("weaponVisible", idx, false) end
      return unpackT(r, 1, r.n)
    end,
    weaponVisible = function(idx, on, ...)
      local f = H.figures[idx]
      if H.alive and f then
        f.gun = on
        if f.on and not GUN then on = false end
      end
      return real.weaponVisible(idx, on, ...)
    end,
    -- the lobby asks "does the figure still wear my operator?" and sets it again if not. While the hero stands there the
    -- answer is yes, as long as the lobby still means the same operator; else it would set it again and again.
    hasModel = function(idx, model, ...)
      local f = H.figures[idx]
      if H.alive and f and model ~= nil then
        H.bo7Model = model
        once("bo7 name " .. type(model), "BO7 asks for its own model as " .. type(model) .. " " .. tostring(model))
      end
      if H.alive and f and f.on then
        local other = false                         -- a closed lobby can still be in memory with the operator from before
        for w in pairs(H.widgets) do
          local d = get(w, "_characterIndex") == idx and get(w, "_characterData")
          if type(d) == "table" then
            if same(d.skinRef, f.args[3]) and same(d.operatorRef, f.args[2]) then return true end
            other = true
          end
        end
        if other then return real.hasModel(idx, model, ...) end
        return true
      end
      local r = pack(real.hasModel(idx, model, ...))
      if H.alive and f then once("bo7 has " .. tostring(r[1]), "BO7's own model on figure " .. idx .. " = " .. tostring(r[1])) end
      return unpackT(r, 1, r.n)
    end,
  }

  -- the game's functions are changed only when every one of them is there
  local function hookFigures()
    if H.hooked or H.noHook then return end
    local CC = rawget(G, "ClientCharacter")
    if CC == nil then return end
    local found = {}
    for name, hex in pairs(FN) do
      local f = get(CC, KH(hex))
      if type(f) ~= "function" and name ~= "reset" and name ~= "loaded" then
        once("missing", "waiting: ClientCharacter has no " .. name .. " yet")
        return
      end
      found[name] = f
    end
    for name, f in pairs(found) do real[name] = f end
    H.hooked = true
    for name, w in pairs(wrap) do
      if real[name] then
        local k = KH(FN[name])
        if not pcall(rawset, CC, k, w) or get(CC, k) ~= w then pcall(function() CC[k] = w end) end
        if get(CC, k) ~= w then H.noHook = name end
      end
    end
    if H.noHook then
      log("OFF: ClientCharacter." .. H.noHook .. " cannot be changed")
      H.stop()
      return
    end
    H.CC = CC
    log("ready (" .. heroes() .. " heroes)")
  end

  local function hookBuilder()
    local LUI_ = rawget(G, "LUI")
    H.builders = H.builders or {}
    for _, b in ipairs({ rawget(G, "MenuBuilder") or false, named(LUI_, "MenuBuilder") or false }) do
      if type(b) == "table" and not H.builders[b] then
        local key, f = "BuildRegisteredType", get(b, "BuildRegisteredType")
        if f == nil and type(hashName) == "function" then
          key = hashName("BuildRegisteredType")
          f = get(b, key)
        end
        if type(f) == "function" then
          H.builders[b] = true
          pcall(function()
            b[key] = function(ref, ...)
              if not H.alive then return f(ref, ...) end
              local r = pack(f(ref, ...))
              if r[1] ~= nil and (ref == "ClientCharacterWidget" or hexOf(ref) == WIDGET) then H.widgets[r[1]] = true end
              return unpackT(r, 1, r.n)
            end
          end)
        end
      end
    end
  end

  -- twice a second: a new pick, a cleared pick, and "has the game the model now?"
  local function tick()
    H.ms = H.ms + STEP
    if not inFrontend() then H.figures = {}; return end
    hookFigures()
    if not H.hooked or H.noHook then return end
    local body = wanted()
    for idx, f in pairs(H.figures) do
      if body and f.body ~= body then
        show(idx, f, body)
      elseif not body and f.body then
        restore(idx, f)
      elseif f.body then
        look(idx, f)
      end
    end
  end
  H.tick = tick

  function H.stop()
    H.alive = false
    if H.hooked then
      for idx, f in pairs(H.figures) do if f.on and inFrontend() then pcall(restore, idx, f) end end
      local CC = rawget(G, "ClientCharacter")
      for name, w in pairs(wrap) do
        local k = KH(FN[name])
        if real[name] and get(CC, k) == w then
          if not pcall(rawset, CC, k, real[name]) then pcall(function() CC[k] = real[name] end) end
        end
      end
    end
    H.figures = {}
  end

  local function root()
    local LUI_ = rawget(G, "LUI")
    local f = named(LUI_, "GetRoot")
    if type(f) == "function" then
      local ok, r = pcall(f)
      if ok and r ~= nil then return r end
    end
    return named(LUI_, "primaryRoot")
  end
  local function parent(e)
    local ok, p = pcall(function() return e:getParent() end)
    return ok and p or nil
  end
  local function startTimer()
    if not H.alive then return end
    if H.timer and parent(H.timer) ~= nil then return end
    local r = root()
    if r == nil then return end
    pcall(function()
      local t = rawget(G, "LUI").UIElement.new()
      pcall(function() t:SetHandleMouse(false) end)
      r:addElement(t)
      H.timer = t
      local function loop()
        if not H.alive or H.timer ~= t then return end
        pcall(tick)
        local ok, a = pcall(function() return t:Wait(STEP) end)
        if ok and a then a.onComplete = loop else H.timer = nil end
      end
      loop()
    end)
  end

  local function start()
    if not H.alive then return end
    pcall(hookBuilder)
    if inFrontend() then pcall(hookFigures) end
    pcall(startTimer)
  end
  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then pcall(K.onRequire, start) end
  start()
  log("loaded")
end
'''
